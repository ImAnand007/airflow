from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from ..audio_stop import StopMark, authorize_stop, capture_stop


@dataclass(frozen=True)
class CancellationMark:
    revision: int
    live_stop: StopMark | None


@dataclass(frozen=True)
class ObservationMark:
    cancellation_revision: int
    observation_epoch: int


class Cancellation:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revision = 0
        self._observation_epoch = 0
        self._own_stop: int | None = None

    def capture(self, stop_flag: object | None) -> CancellationMark:
        """Snapshot the cancellation revision and live stop state at scheduling."""
        with self._lock:
            mark = capture_stop(stop_flag) if _has_stop(stop_flag) else None
            return CancellationMark(self._revision, mark)

    def stop(self, stop_flag: object | None,
             invalidate: Callable[[], None] | None = None) -> None:
        """Advance the revision, raise the live stop flag and invalidate the visible observation."""
        with self._lock:
            self._revision += 1
            self._observation_epoch += 1
            if _has_stop(stop_flag):
                self._raise_stop(stop_flag)
            if invalidate is not None:
                invalidate()

    def arrive(self) -> int:
        """The cancellation revision a request arrived under."""
        with self._lock:
            return self._revision

    def release(self, arrival: int, stop_flag: object | None) -> None:
        """Clear the stop this server raised before a request arrived, never one from the person."""
        with self._lock:
            clear_if_current = getattr(stop_flag, "clear_if_current", None)
            if self._revision != arrival or self._own_stop is None or not callable(clear_if_current):
                return

            clear_if_current(self._own_stop)

    def capture_observation(self) -> ObservationMark:
        """Start a fresh observation and snapshot the cancellation state it belongs to."""
        with self._lock:
            self._observation_epoch += 1
            return ObservationMark(self._revision, self._observation_epoch)

    def keep_observation(self, mark: ObservationMark, remember: Callable[[], None]) -> bool:
        """Remember a fresh observation only when no stop or newer observation replaced it."""
        with self._lock:
            if not self._is_current_observation(mark):
                return False

            remember()
            return True

    def discard_observation(self, mark: ObservationMark, invalidate: Callable[[], None]) -> None:
        """Invalidate the screen for a failed observation only when no newer one replaced it."""
        with self._lock:
            if self._is_current_observation(mark):
                invalidate()

    def _is_current_observation(self, mark: ObservationMark) -> bool:
        return self._revision == mark.cancellation_revision and self._observation_epoch == mark.observation_epoch

    def begin(self, mark: CancellationMark, stop_flag: object) -> bool:
        """Allow an operation to start and clear only stops older than its mark."""
        with self._lock:
            if not _has_stop(stop_flag):
                return self._revision == mark.revision
            if self._revision != mark.revision:
                if not stop_flag.is_set():
                    self._raise_stop(stop_flag)
                return False
            if mark.live_stop is None:
                return not stop_flag.is_set()
            return authorize_stop(stop_flag, mark.live_stop)

    def is_current(self, mark: CancellationMark) -> bool:
        """Whether no stop was requested after the mark was captured."""
        with self._lock:
            return self._revision == mark.revision

    def _raise_stop(self, stop_flag: object) -> None:
        before = capture_stop(stop_flag)
        is_raised_by_the_person = before.is_set and before.revision != self._own_stop

        stop_flag.set()
        # A stop of the person landing in between moves the revision further, so it is never cleared as ours.
        self._own_stop = None if before.revision is None or is_raised_by_the_person else before.revision + 1


def _has_stop(stop_flag: object | None) -> bool:
    if stop_flag is None:
        return False
    return all(callable(getattr(stop_flag, name, None)) for name in ("set", "clear", "is_set"))
