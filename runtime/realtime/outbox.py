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


class Outbox:
    def __init__(self, capacity: int = MAXIMUM_PENDING_MESSAGES) -> None:
        self._capacity = capacity
        self._condition = threading.Condition()
        self._pending: deque[tuple[Kind, Callable[[], None]]] = deque()
        self._closed = False
        self._active = False
        self._thread = threading.Thread(target=self._run, name="freefall-outbound", daemon=True)
        self._thread.start()

    def submit(self, kind: Kind, send: Callable[[], None]) -> bool:
        """Queue one provider send, dropping the oldest replaceable message when full."""
        with self._condition:
            if self._closed:
                return False
            if len(self._pending) >= self._capacity and not self._drop_for(kind):
                return False
            self._pending.append((kind, send))
            self._condition.notify_all()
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
        """Queue a response cancellation ahead of pending sends, keeping user speech."""
        with self._condition:
            if self._closed:
                return False
            self._pending.appendleft((Kind.CONTROL, send))
            self._condition.notify_all()
            return True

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

    def _drop_for(self, kind: Kind) -> bool:
        if kind == Kind.AUDIO:
            replaceable = (Kind.AUDIO,)
        elif kind == Kind.PICTURE:
            replaceable = (Kind.PICTURE,)
        else:
            replaceable = (Kind.AUDIO, Kind.PICTURE)
        for index, (queued, _) in enumerate(self._pending):
            if queued in replaceable:
                del self._pending[index]
                return True
        return False

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._pending and not self._closed:
                    self._condition.wait()
                if not self._pending:
                    return
                _, send = self._pending.popleft()
                self._active = True
            try:
                send()
            except Exception:  # noqa: BLE001  a failed provider send must not stop later sends
                _log.warning("realtime outbound send failed")
            finally:
                with self._condition:
                    self._active = False
                    self._condition.notify_all()
