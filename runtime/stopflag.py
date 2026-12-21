from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager


class StopFlag:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._revision = 0
        self._lock = threading.Lock()
        self._local = threading.local()

    def revision(self) -> int:
        """Return the current cancellation generation."""
        with self._lock:
            return self._revision

    def set(self) -> None:
        """Stop the active command and advance the cancellation generation."""
        self.set_if_current(None)

    def set_if_current(self, revision: int | None) -> bool:
        """Apply a delayed stop only to its original revision, or always for immediate input."""
        with self._lock:
            if revision is not None and self._revision != revision:
                return False

            self._revision += 1
            self._event.set()
            return True

    def clear(self) -> None:
        """Reset cancellation for the next command."""
        with self._lock:
            self._event.clear()

    def clear_if_current(self, revision: int) -> bool:
        """Clear cancellation only when no newer stop has happened."""
        with self._lock:
            if self._revision != revision:
                return False

            self._event.clear()
            return True

    @contextmanager
    def cancel_when(self, cancelled: Callable[[], bool]) -> Iterator[None]:
        """Include a worker's cancellation without affecting other threads or the stop revision."""
        previous = getattr(self._local, "cancelled", None)
        self._local.cancelled = cancelled if previous is None else lambda: previous() or cancelled()
        try:
            yield
        finally:
            self._local.cancelled = previous

    def is_set(self) -> bool:
        """Check whether cancellation is pending."""
        cancelled = getattr(self._local, "cancelled", None)
        if cancelled is not None and cancelled():
            return True
        with self._lock:
            return self._event.is_set()
