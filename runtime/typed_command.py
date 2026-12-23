from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from . import wire
from .command_queue import Command, CommandQueue

COMMAND_BUSY_MESSAGE = "another command is already running"
CANCEL_FAILURE_MESSAGE = "canceling the live command failed"


@dataclass(frozen=True)
class TypedCommandCallbacks:
    send: Callable[[object], None]
    send_transcript: Callable[[object, str, str], None]
    log: Callable[[str], None]


class TypedCommandLease:
    def __init__(self, live: object) -> None:
        self._owner = getattr(live, "command_owner", None)
        self._token = object()
        self._is_held = False

    def acquire(self) -> bool:
        """Take ownership unless another command already owns the live session."""
        if self._owner is None:
            return True

        self._is_held = bool(self._owner.try_acquire(self._token))
        return self._is_held

    def release(self) -> None:
        """Release ownership when this lease acquired it."""
        if not self._is_held:
            return

        self._is_held = False
        self._owner.release(self._token)


class TypedCommandRunner:
    def __init__(self, queue: CommandQueue, live: object, callbacks: TypedCommandCallbacks) -> None:
        self._queue = queue
        self._live = live
        self._callbacks = callbacks

    def run(self, command: Command, stop_flag: object | None) -> None:
        """Prepare and run one typed command, canceling it on failure and releasing ownership."""
        lease = TypedCommandLease(self._live)
        if not lease.acquire():
            self._callbacks.send(wire.Error(COMMAND_BUSY_MESSAGE, False))
            return

        started = False
        try:
            self._live.deliberate = True
            if not self._queue.start_if_current(command.generation, stop_flag):
                return

            started = True
            self._start()
            report = self._live.finish(command.text, command.lang)
            self._callbacks.send_transcript(report, command.text, command.lang)
        except BaseException:
            self._cancel_after_failure(started)
            raise
        finally:
            lease.release()

    def _start(self) -> None:
        self._live.start()
        self._live.last_site = None
        self._live.speech_started()

    def _cancel_after_failure(self, is_started: bool) -> None:
        cancel = getattr(self._live, "cancel", None)
        if not is_started or cancel is None:
            return

        try:
            cancel()
            self._live.notify("state", value="idle", failed=True)
        except BaseException as error:
            self._report_cleanup_failure(error)

    def _report_cleanup_failure(self, error: BaseException) -> None:
        message = f"{CANCEL_FAILURE_MESSAGE}: {type(error).__name__}"
        try:
            self._callbacks.log(message)
        except BaseException:  # noqa: BLE001  the original command failure must not be masked
            return
