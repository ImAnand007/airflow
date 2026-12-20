from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from . import wire
from .safety import Confirmer, Risk

_WAIT_SLICE_SECONDS = 0.02


@dataclass
class _Question:
    question_id: str
    answered: threading.Event
    accepted: bool = False
    cancelled: bool = False
    is_resolved: bool = False
    is_released: bool = False


class WireConfirmer(Confirmer):
    def __init__(self, send: Callable[[object], bool | None], timeout: float = 30.0,
                 is_stopped: Callable[[], bool] | None = None) -> None:
        self._send = send
        self.timeout = timeout
        self._is_stopped_predicate = is_stopped
        self._lock = threading.Lock()
        self._pending: dict[str, _Question] = {}

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Send a confirmation request and wait for its first answer, cancel, stop or timeout."""
        if self._stopped():
            return False

        from .describe import confirmation_detail
        request = wire.ConfirmRequest(
            f"c-{secrets.token_hex(4)}", question, risk.kind, self.timeout,
            confirmation_detail(risk, lang_code),
        )
        pending = _Question(request.id, threading.Event())

        with self._lock:
            if self._pending:
                return False
            self._pending[request.id] = pending

        try:
            return self._wait_for_answer(request, pending)
        finally:
            self._forget(pending)

    def deliver(self, question_id: str, accepted: bool) -> None:
        """Record the first answer for a pending question and ignore later replies."""
        with self._lock:
            pending = self._pending.get(question_id)
            if pending is None or pending.is_resolved or not pending.is_released:
                return

            pending.accepted = accepted
            pending.is_resolved = True
            pending.answered.set()

    def cancel_pending(self) -> None:
        """Cancel the pending question, if any, so it cannot be accepted."""
        with self._lock:
            pending = next(iter(self._pending.values()), None)
            if pending is None:
                return

            pending.cancelled = True
            pending.is_resolved = True
            pending.answered.set()

    def _wait_for_answer(self, request: wire.ConfirmRequest, pending: _Question) -> bool:
        if not self._release(pending):
            return False
        if self._stopped():
            return False

        try:
            if self._send(request) is False:
                return False
        except wire.WireError:
            return False

        replied = self._wait_until_answered(pending)
        if self._stopped():
            self.cancel_pending()

        accepted, reason = self._finish(pending, replied)
        try:
            closed = self._send(wire.ConfirmClosed(request.id, reason))
        except wire.WireError:
            return False

        return accepted and closed is not False and not self._stopped()

    def _wait_until_answered(self, pending: _Question) -> bool:
        deadline = time.monotonic() + self.timeout

        while not pending.answered.is_set():
            if self._stopped():
                self.cancel_pending()
                return False

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False

            pending.answered.wait(min(_WAIT_SLICE_SECONDS, remaining))

        return True

    def _stopped(self) -> bool:
        if self._is_stopped_predicate is None:
            return False

        try:
            return bool(self._is_stopped_predicate())
        except Exception:  # noqa: BLE001  fail closed: an unreadable stop state denies confirmation
            return True

    def _release(self, pending: _Question) -> bool:
        with self._lock:
            if pending.is_resolved or pending.cancelled:
                return False

            pending.is_released = True
            return True

    def _finish(self, pending: _Question, replied: bool) -> tuple[bool, str]:
        with self._lock:
            if not pending.is_resolved:
                pending.is_resolved = True

            accepted = replied and pending.accepted and not pending.cancelled
            return accepted, _close_reason(replied, pending)

    def _forget(self, pending: _Question) -> None:
        with self._lock:
            if self._pending.get(pending.question_id) is pending:
                del self._pending[pending.question_id]


def _close_reason(replied: bool, pending: _Question) -> str:
    if pending.cancelled:
        return "cancelled"
    return "answered" if replied else "timeout"
