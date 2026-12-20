from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class ResumeTicket:
    transition_id: int
    was_suppressed: bool


class StateEvents:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revision = 0
        self._transition_id = 0
        self._is_suppressed = False

    def suppress(self) -> None:
        """Stop service state events and invalidate any state waiting to be written."""
        with self._lock:
            self._transition_id += 1
            self._revision += 1
            self._is_suppressed = True

    def begin_resume(self) -> ResumeTicket:
        """Let state events through and return a ticket for restoring suppression on failure."""
        with self._lock:
            ticket = ResumeTicket(self._transition_id + 1, self._is_suppressed)
            self._transition_id += 1
            self._revision += 1
            self._is_suppressed = False
            return ticket

    def restore_suppression(self, ticket: ResumeTicket) -> None:
        """Restore suppression after a failed start unless another transition replaced it."""
        if not ticket.was_suppressed:
            return

        with self._lock:
            if ticket.transition_id != self._transition_id:
                return

            self._transition_id += 1
            self._revision += 1
            self._is_suppressed = True

    def resume_when(self, is_allowed: Callable[[], bool]) -> bool:
        """Let state events through only when the caller is still the current transition."""
        with self._lock:
            if not is_allowed():
                return False

            self._transition_id += 1
            self._revision += 1
            self._is_suppressed = False
            return True

    def is_suppressed(self) -> bool:
        """Whether service state events are being held back."""
        with self._lock:
            return self._is_suppressed

    def emit_service(self, value: str, build: Callable[[str], object],
                     send: Callable[[object, Callable[[], bool]], bool]) -> bool:
        """Build and write a service state event only while it is still the latest state."""
        token = self._claim_event()
        if token is None:
            return False

        return self._write_when_current(token, build(value), send)

    def emit_transition(self, value: str, build: Callable[[str], object],
                        send: Callable[[object, Callable[[], bool]], bool]) -> bool:
        """Build and write a server state transition only while it is still the latest state."""
        token = self._claim_transition()
        return self._write_when_current(token, build(value), send)

    def is_current(self, token: int) -> bool:
        """Whether a state token has not been replaced by a newer state or transition."""
        with self._lock:
            return token == self._revision

    def _claim_event(self) -> int | None:
        with self._lock:
            if self._is_suppressed:
                return None

            self._revision += 1
            return self._revision

    def _claim_transition(self) -> int:
        with self._lock:
            self._transition_id += 1
            self._revision += 1
            return self._revision

    def _write_when_current(self, token: int, record: object,
                            send: Callable[[object, Callable[[], bool]], bool]) -> bool:
        return send(record, lambda: self.is_current(token))
