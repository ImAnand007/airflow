from __future__ import annotations

import threading
from dataclasses import dataclass

from ..audio_stop import StopMark, authorize_stop, capture_stop


@dataclass(frozen=True)
class CancellationMark:
    revision: int
    live_stop: StopMark | None


class Cancellation:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revision = 0

    def capture(self, stop_flag: object | None) -> CancellationMark:
        """Snapshot the cancellation revision and live stop state at scheduling."""
        with self._lock:
            mark = capture_stop(stop_flag) if _has_stop(stop_flag) else None
            return CancellationMark(self._revision, mark)

    def stop(self, stop_flag: object | None) -> None:
        """Advance the revision and raise the live stop flag when one exists."""
        with self._lock:
            self._revision += 1
            if _has_stop(stop_flag):
                stop_flag.set()

    def begin(self, mark: CancellationMark, stop_flag: object) -> bool:
        """Allow an operation to start and clear only stops older than its mark."""
        with self._lock:
            if not _has_stop(stop_flag):
                return self._revision == mark.revision
            if self._revision != mark.revision:
                _raise_stop(stop_flag)
                return False
            if mark.live_stop is None:
                return not stop_flag.is_set()
            return authorize_stop(stop_flag, mark.live_stop)

    def is_current(self, mark: CancellationMark) -> bool:
        """Whether no stop was requested after the mark was captured."""
        with self._lock:
            return self._revision == mark.revision


def _has_stop(stop_flag: object | None) -> bool:
    if stop_flag is None:
        return False
    return all(callable(getattr(stop_flag, name, None)) for name in ("set", "clear", "is_set"))


def _raise_stop(stop_flag: object) -> None:
    if not stop_flag.is_set():
        stop_flag.set()
