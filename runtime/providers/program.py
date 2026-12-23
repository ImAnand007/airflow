from __future__ import annotations

import json
import shutil
import tempfile
import time
from dataclasses import replace
from typing import Callable, Iterator, Protocol

from ..actions import Action, LineStream
from ..errors import Interrupted, Unanswered
from ..snapshot import Snapshot
from ..planner import BrainError, Call, system_prompt, user_message
from .catalogue import ProgramSettings
from .process import Process, Runner, subprocess_runner
from .warm import WarmPool

Arguments = Callable[[str, str], list[str]]
Message = Callable[[str], str]
Parser = Callable[[Call], "StreamParser"]


class StreamParser(Protocol):
    @property
    def finished(self) -> bool:
        """Whether the program has declared this reply complete."""
        ...

    def feed(self, line: str) -> str:
        """The text delta one raw output line carries, or an empty string."""
        ...


def json_event(line: str) -> dict[str, object] | None:
    """One line of a program's JSON output as an object, or None when it is not JSON."""
    stripped = line.strip()
    if not stripped.startswith("{"):
        return None
    try:
        event = json.loads(stripped)
    except (ValueError, RecursionError):
        return None

    return event if isinstance(event, dict) else None


class ProgramProvider:
    name = ""

    def __init__(self, settings: ProgramSettings, which: Callable[..., str | None] = shutil.which,
                 runner: Runner = subprocess_runner, cwd: str | None = None, sees_content: bool | None = None):
        self._settings = settings
        self._which = which
        self._runner = runner
        self._cwd = cwd
        self._sees_content = sees_content

    def with_model(self, model: str) -> ProgramProvider:
        """Return a provider pinned to model with the same collaborators."""
        return self._with_settings(replace(self._settings, model=model))

    def _with_settings(self, settings: ProgramSettings) -> ProgramProvider:
        raise BrainError(f"the {self.name} program does not support model selection")

    def usable(self) -> bool:
        """Whether the program is on this machine's PATH."""
        return self._which(self._settings.binary) is not None

    def warm(self) -> None:
        """By default a program has no waiting process to start."""
        return None

    def _binary_path(self) -> str:
        binary = self._which(self._settings.binary)
        if binary is None:
            raise BrainError(f"the {self.name} program is not installed")

        return binary

    def _working_directory(self) -> str:
        if self._cwd is None:
            self._cwd = tempfile.mkdtemp(prefix="airflow-planner-")

        return self._cwd

    def _content(self) -> bool:
        if self._sees_content is None:
            from ..fast import config
            self._sees_content = str(config().get("cloud_sees", "content")) == "content"

        return self._sees_content


class ProgramBrain:
    cloud = True
    limited_reasoning: bool = False

    def __init__(self, name: str, model: str, arguments: Arguments, parser: Parser, runner: Runner,
                 cwd: str, timeout_in_seconds: float, sees_content: bool,
                 pool: WarmPool | None = None, message: Message | None = None,
                 thinking_arguments: Arguments | None = None):
        self.name = name
        self.model = model
        self.sees_content = sees_content
        self._arguments = arguments
        self._parser = parser
        self._runner = runner
        self._cwd = cwd
        self._timeout_in_seconds = timeout_in_seconds
        self._pool = pool
        self._message = message
        self._thinking_arguments = thinking_arguments
        self.last = Call()
        self.origin: Snapshot | None = None
        self._process: Process | None = None
        self._is_left = False

    def warm(self) -> None:
        """Start the program that waits for the next request, when it has a waiting mode.

        It is started with the instructions alone. Never raises: a failure here only means the
        request starts the program itself.
        """
        if self._pool is None:
            return
        try:
            self._pool.warm()
        except (BrainError, OSError):
            return

    def leave(self) -> None:
        """End the program of a reply nobody waits for, from another thread and without waiting for it."""
        self._is_left = True
        if self._process is not None:
            self._process.kill()

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        """Run the program on the request and yield the actions of its reply as they arrive."""
        call = self.last = Call(provider=self.name, model=self.model)
        system = system_prompt()
        request = user_message(lang, transcript, snap, history, private=self.cloud and not self.sees_content,
                               notes=notes, values=True, vault=getattr(self, "vault", None), cloud=self.cloud,
                               origin=self.origin)
        started = time.perf_counter()
        lines = LineStream()
        parser = self._parser(call)
        process: Process | None = None
        try:
            waiting = None
            thinking_arguments = self._thinking_arguments if self.limited_reasoning else None
            if self._pool is not None and self._message is not None and thinking_arguments is None:
                waiting = self._pool.take()
            if waiting is not None:
                process = self._process = waiting
                self._check_awaited()
                process.send(self._message(request))
            else:
                arguments = thinking_arguments or self._arguments
                process = self._process = self._runner(arguments(system, request), self._cwd, self._timeout_in_seconds)
                self._check_awaited()
            for raw in process.lines():
                delta = parser.feed(raw)
                if delta and call.ms_first_token is None:
                    call.ms_first_token = round((time.perf_counter() - started) * 1e3, 1)

                call.text += delta
                actions = lines.feed(delta)
                if actions:
                    call.ms_first_line = self._first_line(call, started)
                    yield from actions
                if waiting is not None and parser.finished:
                    break
            if waiting is None:
                result = process.result()
                if result.returncode != 0:
                    self._cut(call, lines)
                    raise BrainError(f"{self.name} exited with status {result.returncode}")
            elif not parser.finished:
                self._cut(call, lines)
                raise self._failure(f"{self.name} ended before it finished", call, waiting)
            for action in lines.finish():
                call.ms_first_line = self._first_line(call, started)
                yield action
            if not call.text.strip():
                raise BrainError(f"{self.name} returned an empty answer")
        except TimeoutError as error:
            raise BrainError(f"{self.name} did not answer within {self._timeout_in_seconds:g} seconds") from error
        except (OSError, UnicodeError, ValueError):
            raise self._failure(f"the {self.name} program failed", call, waiting) from None
        finally:
            if process is not None:
                process.stop()
            call.ms_total = round((time.perf_counter() - started) * 1e3, 1)
            call.errors = lines.errors

    def _check_awaited(self) -> None:
        if self._is_left:
            raise Interrupted(f"{self.name}: nobody waits for this reply")

    @staticmethod
    def _failure(message: str, call: Call, waiting: Process | None) -> BrainError:
        """A program that died while it waited says nothing about the request, so a fresh one may answer it."""
        if waiting is not None and not call.text:
            return Unanswered(message)

        return BrainError(message)

    @staticmethod
    def _cut(call: Call, lines: LineStream) -> None:
        call.cut = True
        if lines.buf.strip():
            lines.errors.append("unfinished line not run")

    @staticmethod
    def _first_line(call: Call, started: float) -> float | None:
        if call.ms_first_line is None:
            return round((time.perf_counter() - started) * 1e3, 1)

        return call.ms_first_line
