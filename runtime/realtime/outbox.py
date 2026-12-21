from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable, Sequence
from enum import StrEnum

MAXIMUM_PENDING_MESSAGES = 128
SHUTDOWN_DRAIN_IN_SECONDS = 0.05
SHUTDOWN_JOIN_IN_SECONDS = 0.05

_log = logging.getLogger(__name__)


class Kind(StrEnum):
    AUDIO = "audio"
    PICTURE = "picture"
    CONTROL = "control"
    TURN = "turn"
    TERMINAL = "terminal"
    CANCEL = "cancel"


class Outbox:
    def __init__(self, capacity: int = MAXIMUM_PENDING_MESSAGES,
                 on_failure: Callable[[], None] | None = None) -> None:
        self._capacity = capacity
        self._on_failure = on_failure
        self._condition = threading.Condition()
        self._pending: deque[tuple[Kind, Callable[[], None]]] = deque()
        self._closed = False
        self._failed = False
        self._active = False
        self._thread = threading.Thread(target=self._run, name="freefall-outbound", daemon=True)
        self._thread.start()

    @property
    def is_closed(self) -> bool:
        """Whether the outbox no longer accepts traffic."""
        with self._condition:
            return self._closed

    @property
    def is_failed(self) -> bool:
        """Whether the outbox stopped after a send failure or saturation."""
        with self._condition:
            return self._failed

    def submit(self, kind: Kind, send: Callable[[], None]) -> bool:
        """Queue one provider send, replacing only the latest picture or oldest audio when full."""
        failed = False
        with self._condition:
            if self._closed or self._failed:
                return False
            if not self._make_room(kind):
                failed = self._fail_locked()
            else:
                self._pending.append((kind, send))
                self._condition.notify_all()

        if failed:
            self._report_failure()
            return False

        return True

    def submit_many(self, kind: Kind, sends: Sequence[Callable[[], None]]) -> bool:
        """Queue several provider sends as one indivisible item in order."""
        if not sends:
            return True

        def send_all() -> None:
            for send in sends:
                send()

        return self.submit(kind, send_all)

    def cancel(self, send: Callable[[], None]) -> bool:
        """Drop stale output while keeping audio and terminal answers, then queue one cancellation."""
        failed = False
        with self._condition:
            if self._closed or self._failed:
                return False
            self._pending = deque(
                item for item in self._pending if item[0] in (Kind.AUDIO, Kind.TERMINAL))
            if len(self._pending) >= self._capacity:
                failed = self._fail_locked()
            else:
                self._pending.appendleft((Kind.CANCEL, send))
                self._condition.notify_all()

        if failed:
            self._report_failure()
            return False

        return True

    def fail(self) -> None:
        """Stop accepting traffic and discard pending sends after a failure."""
        with self._condition:
            self._fail_locked()

    def close(self, *, drain: bool, timeout_in_seconds: float = SHUTDOWN_DRAIN_IN_SECONDS) -> None:
        """Stop accepting sends, optionally drain briefly, discard the rest and join bounded."""
        with self._condition:
            self._closed = True
            if not drain:
                self._pending.clear()
            self._condition.notify_all()
            if drain:
                self._condition.wait_for(
                    lambda: not self._pending and not self._active, timeout_in_seconds)
            self._pending.clear()
            self._condition.notify_all()

        if self._thread is not threading.current_thread():
            self._thread.join(SHUTDOWN_JOIN_IN_SECONDS)

    def _make_room(self, kind: Kind) -> bool:
        if kind == Kind.PICTURE:
            self._pending = deque(item for item in self._pending if item[0] != Kind.PICTURE)
            return len(self._pending) < self._capacity
        if len(self._pending) < self._capacity:
            return True
        if kind == Kind.AUDIO:
            return self._remove_kind(Kind.AUDIO)
        return self._remove_kind(Kind.PICTURE)

    def _remove_kind(self, kind: Kind) -> bool:
        for index, (queued, _) in enumerate(self._pending):
            if queued == kind:
                del self._pending[index]
                return True
        return False

    def _fail_locked(self) -> bool:
        if self._failed:
            return False
        self._failed = True
        self._pending.clear()
        self._condition.notify_all()
        return True

    def _report_failure(self) -> None:
        if self._on_failure is not None:
            self._on_failure()

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._pending and not self._closed and not self._failed:
                    self._condition.wait()
                if self._failed or not self._pending:
                    return
                _, send = self._pending.popleft()
                self._active = True
            failed = False
            try:
                send()
            except Exception:  # noqa: BLE001  a failed provider send must fail closed
                _log.warning("realtime outbound send failed")
                with self._condition:
                    failed = self._fail_locked()
            finally:
                with self._condition:
                    self._active = False
                    self._condition.notify_all()
            if failed:
                self._report_failure()
                return
