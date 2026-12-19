from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

# How far back the trail reaches. A sentence is decided at the latest when it ends, and the
# speech model keeps 20 s of audio; a word said longer ago than this is not resolved (the
# sentence then goes the usual way).
TRAIL_IN_SECONDS = 12.0
# 50 positions a second: a pointer crossing a 20-point button at a brisk 400 points a second is
# still read on it twice.
POLL_INTERVAL_IN_SECONDS = 0.02
STOP_TIMEOUT_IN_SECONDS = 0.5
# The longest a resolution waits for the pointer to be read up to a moment that has not come yet.
LONGEST_WAIT_IN_SECONDS = 1.0
# A pointer nobody had moved for this long when the sentence began, and that stays where it was
# while it is said, was left there: it points at nothing ("copy this" then means what is selected).
RESTING_AFTER_IN_SECONDS = 8.0
MOVED_BY_IN_POINTS = 3.0


def _is_finite(value) -> bool:
    """Whether a pointer coordinate is a finite number, so a broken source cannot point anywhere."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True)
class PointerSample:
    time_in_seconds: float
    x: float
    y: float


class PointerSource(Protocol):
    def position(self) -> tuple[float, float] | None:
        """Where the pointer is now, in global points with the origin at the top left."""


class SystemPointer:
    def position(self) -> tuple[float, float] | None:
        """Where the pointer is now (runtime/keys.py). Reading it posts nothing."""
        from . import keys

        return keys.pointer_position()

    def idle_in_seconds(self) -> float:
        """How long ago the user's hand last moved the pointer."""
        from . import keys

        return keys.pointer_idle_seconds()


class PointerTrail:
    def __init__(self, length_in_seconds: float = TRAIL_IN_SECONDS):
        self.length_in_seconds = length_in_seconds
        self._samples: deque[PointerSample] = deque()
        self._lock = threading.Lock()

    def add(self, sample: PointerSample) -> None:
        """Keep one position and let go of those older than the trail's length. A reading that is
        not two finite coordinates is dropped: a word is never resolved to a place that is nowhere."""
        if not _is_finite(sample.x) or not _is_finite(sample.y):
            return
        with self._lock:
            self._samples.append(sample)
            oldest_kept = sample.time_in_seconds - self.length_in_seconds
            while self._samples and self._samples[0].time_in_seconds < oldest_kept:
                self._samples.popleft()

    def between(self, start_in_seconds: float, end_in_seconds: float) -> list[PointerSample]:
        """The positions inside the span, led by the last one before it (where the pointer was
        when the span began)."""
        with self._lock:
            samples = list(self._samples)

        before = [sample for sample in samples if sample.time_in_seconds < start_in_seconds][-1:]
        inside = [sample for sample in samples if start_in_seconds <= sample.time_in_seconds <= end_in_seconds]
        return before + inside

    def has_moved(self, until_in_seconds: float = math.inf) -> bool:
        """Whether the pointer went anywhere over the trail, counting only the positions read up to
        `until_in_seconds`."""
        with self._lock:
            samples = [sample for sample in self._samples if sample.time_in_seconds <= until_in_seconds]

        return any(abs(sample.x - samples[0].x) > MOVED_BY_IN_POINTS or abs(sample.y - samples[0].y) > MOVED_BY_IN_POINTS
                   for sample in samples)

    def clear(self) -> None:
        with self._lock:
            self._samples.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._samples)


class PointerRecorder:
    def __init__(self, source: PointerSource, clock: Callable[[], float] = time.monotonic,
                 interval_in_seconds: float = POLL_INTERVAL_IN_SECONDS):
        self.source = source
        self.trail = PointerTrail()
        self.clock = clock
        self.interval_in_seconds = interval_in_seconds
        self._stopped: threading.Event | None = None
        self._thread: threading.Thread | None = None
        self._was_resting = False

    def start(self) -> None:
        """Begin reading the pointer, on an empty trail. A recorder already running carries on."""
        if self._stopped is not None:
            return

        self.trail.clear()
        self._was_resting = self._is_resting()
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stopped,), name="pointer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop reading the pointer and forget every position read."""
        stopped, thread = self._stopped, self._thread
        self._stopped, self._thread = None, None
        if stopped is not None:
            stopped.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(STOP_TIMEOUT_IN_SECONDS)

        self.trail.clear()

    def is_pointing(self, until_in_seconds: float = math.inf) -> bool:
        """Whether the pointer can mean something: it was moved shortly before the sentence, or
        while it was said up to `until_in_seconds` (a nudge after a pointing word does not count)."""
        return not self._was_resting or self.trail.has_moved(until_in_seconds)

    def _is_resting(self) -> bool:
        idle = getattr(self.source, "idle_in_seconds", None)
        if idle is None:
            return False
        try:
            return idle() > RESTING_AFTER_IN_SECONDS
        except Exception:  # noqa: BLE001 - a system that cannot say is treated as a hand that just moved
            return False

    def wait_until(self, seconds: float) -> None:
        """Return once the trail reaches `seconds` on the recorder's clock, waiting at most
        LONGEST_WAIT_IN_SECONDS for a moment that has not come yet."""
        delay = seconds - self.clock()
        if delay > 0:
            time.sleep(min(delay, LONGEST_WAIT_IN_SECONDS))

    def record(self) -> None:
        """Read the pointer once into the trail."""
        position = self.source.position()
        if position is None:
            return

        self.trail.add(PointerSample(self.clock(), position[0], position[1]))

    def _run(self, stopped: threading.Event) -> None:
        while not stopped.is_set():
            self.record()
            stopped.wait(self.interval_in_seconds)
