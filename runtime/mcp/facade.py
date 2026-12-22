from __future__ import annotations

import base64
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import ContextManager, Protocol, runtime_checkable

from .. import target
from ..actions import Action
from ..errors import BrainError
from ..live_results import _safe_error_message
from ..recall.access import untrusted
from ..result import STALE
from . import wire
from .arguments import AUTOMATIC_LANGUAGE
from .cancellation import Cancellation, CancellationMark
from .ending import Ending, ending_of
from .enums import Mode, TaskStatus
from .identity import Identity
from .tasks import TaskRecord, TaskTable


@dataclass(frozen=True)
class Observation:
    text: str
    picture: bytes | None = None


@dataclass(frozen=True)
class ActionResult:
    line: str
    status: str
    detail: str = ""
    is_ok: bool = True


@dataclass(frozen=True)
class _Command:
    text: str
    language: str
    mark: CancellationMark


@runtime_checkable
class Facade(Protocol):
    def observe(self, include_picture: bool) -> Observation:
        """The screen in front as text, and its picture when one was asked for."""
        ...

    def run_task(self, text: str, language: str, arrival: CancellationMark | None = None) -> str:
        """Start a task and return its identifier at once."""
        ...

    def task_status(self, identifier: str) -> TaskRecord | None:
        """One task by identifier, or None when it is unknown."""
        ...

    def tasks(self) -> list[TaskRecord]:
        """Every task the server knows, oldest first."""
        ...

    def act(self, action: Action, language: str) -> ActionResult:
        """Run one action line through the executor and the local rules."""
        ...

    def judge(self, question: str, language: str, arrival: CancellationMark | None = None) -> str:
        """Answer a question about the screen."""
        ...

    def stop(self) -> None:
        """Stop the running task now."""
        ...

    def arrive(self) -> CancellationMark:
        """Mark when a request arrived, so a later stop still reaches it."""
        ...

    def resume(self, arrival: CancellationMark) -> None:
        """Let actions that arrived after freefall_stop run again."""
        ...

    def set_mode(self, mode: str) -> None:
        """Switch between acting, guiding and dry runs."""
        ...

    def serialize(self) -> ContextManager[None]:
        """Hold the facade so a whole action batch and its observation do not interleave."""
        ...


class ServiceFacade:
    def __init__(self, service: object, tasks: TaskTable | None = None, mode: str = Mode.DRY_RUN) -> None:
        self._service = service
        self._tasks = tasks if tasks is not None else TaskTable()
        self._lock = threading.RLock()
        self._mode = Mode(mode)
        self._cancellation = Cancellation()
        self._identity = Identity()

    @contextmanager
    def serialize(self) -> Iterator[None]:
        """Hold the lock across a whole action batch and its observation."""
        with self._lock:
            self._identity.begin_batch()
            try:
                yield
            finally:
                self._identity.end_batch()

    def observe(self, include_picture: bool) -> Observation:
        """Read the app in front into its serialized form, with a picture when asked for one."""
        with self._lock:
            mark = self._cancellation.capture_observation()
            try:
                live = self._ensure_live()
                reader = live.session.reader
                snapshot = _read_screen(reader)
                picture = self._picture(reader, snapshot) if include_picture else None
                observation = Observation(text=snapshot.serialize(values=True), picture=picture)
            except Exception:  # noqa: BLE001  a failed observation must still invalidate the old screen
                self._cancellation.discard_observation(mark, self._identity.clear)
                raise

            self._cancellation.keep_observation(mark, lambda: self._identity.remember(snapshot))
            return observation

    def run_task(self, text: str, language: str, arrival: CancellationMark | None = None) -> str:
        """Start a spoken-style task on its own thread, unless a stop came while it waited; return its identifier."""
        record = self._tasks.create(text)
        command = self._command(text, language, arrival)
        if not self._cancellation.is_current(command.mark):
            self._tasks.finish(record.identifier, TaskStatus.STOPPED, "")
            return record.identifier

        thread = threading.Thread(target=self._run_task, args=(record.identifier, command),
                                  name="freefall-mcp-task", daemon=True)
        thread.start()
        return record.identifier

    def _run_task(self, identifier: str, command: _Command) -> None:
        try:
            ending = self._run_command(command)
        except wire.RpcError as error:
            self._tasks.finish(identifier, TaskStatus.FAILED, error.message)
            return
        except Exception as error:  # noqa: BLE001  a task's failure is its status, not a crash
            self._tasks.finish(identifier, TaskStatus.FAILED, type(error).__name__)
            return
        finally:
            target.clear()

        self._tasks.finish(identifier, ending.status, ending.text)

    def task_status(self, identifier: str) -> TaskRecord | None:
        """One task by identifier, or None when the server does not know it."""
        return self._tasks.get(identifier)

    def tasks(self) -> list[TaskRecord]:
        """Every task the server knows, oldest first."""
        return self._tasks.all()

    def act(self, action: Action, language: str) -> ActionResult:
        """Run one action line through the executor and the local safety rules."""
        with self._lock:
            if self._mode is Mode.GUIDE:
                return ActionResult(line=action.line(), status="guide", detail="guide mode did nothing")
            live = self._ensure_live()
            snapshot = _read_screen(live.session.reader)
            stale = self._identity.check(action, snapshot, self._is_live(live))
            if stale is not None:
                return ActionResult(line=action.line(), status=STALE, detail=stale.detail, is_ok=False)
            result = live.ex.run(action, snapshot, language or self._default_language())
            if result.ok and not getattr(live.ex, "dry_run", False):
                self._identity.record(action, snapshot, result)
            return ActionResult(line=action.line(), status=result.status, detail=result.detail, is_ok=result.ok)

    def judge(self, question: str, language: str, arrival: CancellationMark | None = None) -> str:
        """Answer a question about the screen through the same session a spoken one uses."""
        return self._run_command(self._command(question, language, arrival)).text

    def stop(self) -> None:
        """Stop the running task at once, without waiting for the lock the task holds."""
        self._cancellation.stop(self._live_stop(), self._identity.clear)

    def arrive(self) -> CancellationMark:
        """The stops a request arrived after, read without waiting for the lock."""
        return self._cancellation.capture(self._live_stop())

    def resume(self, arrival: CancellationMark) -> None:
        """Clear an older freefall_stop once what it stopped has ended; a stop of the person stays."""
        with self._lock:
            self._cancellation.release(arrival, self._live_stop())

    def set_mode(self, mode: str) -> None:
        """Switch between acting, guiding and dry runs; an unknown mode is rejected."""
        with self._lock:
            self._mode = Mode(mode)
            self._identity.clear()
            self._apply_mode()

    def _command(self, text: str, language: str, arrival: CancellationMark | None) -> _Command:
        return _Command(text, language, self.arrive() if arrival is None else arrival)

    def _run_command(self, command: _Command) -> Ending:
        with self._lock:
            self._identity.clear()
            live = self._ensure_live()
            if not self._cancellation.begin(command.mark, live.ex.stop):
                return Ending(TaskStatus.STOPPED)
            live.start()
            if not self._cancellation.is_current(command.mark) or self._is_stopped():
                return Ending(TaskStatus.STOPPED)
            live.last_site = None
            live.speech_started()
            with untrusted():
                report = live.finish(command.text, command.language or self._language_of(command.text))
            return ending_of(report, self._is_stopped())

    def _live_stop(self) -> object | None:
        executor = getattr(getattr(self._service, "live", None), "ex", None)
        return getattr(executor, "stop", None)

    def _ensure_live(self) -> object:
        live = getattr(self._service, "live", None)
        if live is None:
            self._build()
            live = self._service.live
            self._apply_mode()
        return live

    def _build(self) -> None:
        try:
            self._service.build()
        except (PermissionError, BrainError) as error:
            reason = getattr(error, "strerror", None) or str(error)    # a file the system refused is not named
            raise wire.RpcError(wire.INTERNAL_ERROR, _safe_error_message(reason)) from error

    def _is_live(self, live: object) -> bool:
        if self._mode is not Mode.ACT:
            return False

        executor = getattr(live, "ex", None)
        return not bool(getattr(executor, "dry_run", False))

    def _apply_mode(self) -> None:
        executor = getattr(getattr(self._service, "live", None), "ex", None)
        if executor is None:
            return
        executor.dry_run = self._mode is not Mode.ACT or bool(getattr(self._service, "dry_run", True))

    def _is_stopped(self) -> bool:
        flag = self._live_stop()
        return bool(flag is not None and flag.is_set())

    def _language_of(self, text: str) -> str:
        if getattr(self._service, "lang", "") != AUTOMATIC_LANGUAGE:
            return self._default_language()

        from transcription import langid
        return langid.detect(text, default=self._default_language())

    def _default_language(self) -> str:
        return getattr(self._service, "default_lang", "en")

    def _picture(self, reader: object, snapshot: object) -> bytes | None:
        from .. import look
        from ..picturebudget import PictureBudget
        from ..picturescreen import PictureScreen
        request = look.PictureRequest(PictureScreen(reader, look.is_enabled), PictureBudget(1))
        picture = request.take(snapshot)
        if picture is None:
            return None

        encoded = _jpeg_bytes(picture.data_url)
        if encoded is None or not request.ok_to_send(snapshot, picture):
            return None

        return encoded


def _read_screen(reader: object) -> object:
    from ..axtree import capture
    return capture(reader, menus=False)


def _jpeg_bytes(data_url: str) -> bytes | None:
    prefix, separator, encoded = str(data_url).partition(",")
    if not separator or not prefix.startswith("data:image/jpeg"):
        return None
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError:
        return None
