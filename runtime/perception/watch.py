from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .motion import Motion
from .schema import Region, View

INTERVAL_IN_SECONDS = 0.2
CONTENTION_TIMEOUT_IN_SECONDS = 0.5
LATE_DRAWING_IN_SECONDS = 0.4


def _wait_on_event(wake: threading.Event, timeout_in_seconds: float) -> bool:
    return wake.wait(timeout_in_seconds)


@dataclass(frozen=True)
class Pacing:
    interval_in_seconds: float = INTERVAL_IN_SECONDS
    contention_timeout_in_seconds: float = CONTENTION_TIMEOUT_IN_SECONDS
    clock: Callable[[], float] = time.monotonic
    wait: Callable[[threading.Event, float], bool] = _wait_on_event


def _next_deadline(previous_deadline: float, interval_in_seconds: float, current_time: float) -> float:
    """Return the first scheduled deadline strictly after the current time."""
    if current_time < previous_deadline:
        return previous_deadline

    missed_intervals = math.floor((current_time - previous_deadline) / interval_in_seconds) + 1

    return previous_deadline + missed_intervals * interval_in_seconds


def _wait_until(deadline: float, pacing: Pacing, wake: threading.Event) -> bool:
    """Wait for the next deadline and report whether the watch was woken early."""
    remaining_in_seconds = deadline - pacing.clock()
    if remaining_in_seconds <= 0:
        return False

    return pacing.wait(wake, remaining_in_seconds)


class Watch:
    def __init__(
        self,
        initial: View,
        capture: Callable[[], View | None],
        stopped: Callable[[], bool],
        pacing: Pacing = Pacing(),
        *,
        on_visual_change: Callable[[], None] | None = None,
    ) -> None:
        self._capture = capture
        self._stopped = stopped
        self._pacing = pacing
        self._motion = Motion(initial)
        self._on_visual_change = on_visual_change
        self._state_lock = threading.Lock()
        self._capture_lock = threading.Lock()
        self._wake = threading.Event()
        self._closed = False
        self._started = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the background watcher once while authorized."""
        if self._has_ended():
            return

        thread = threading.Thread(target=self._run, name="PerceptionWatch", daemon=True)
        with self._state_lock:
            if self._started or self._closed:
                return
            self._started = True
            self._thread = thread

        thread.start()

    def close(self) -> None:
        """Invalidate the watch immediately without waiting for an in-flight capture."""
        with self._state_lock:
            self._closed = True
            self._motion.observe(None)

        self._wake.set()

    def is_current(self, regions: tuple[Region, ...]) -> bool:
        """Check the tracked regions after one serialized synchronous capture."""
        if not isinstance(regions, tuple) or self._has_ended():
            return False
        if not self._capture_lock.acquire(timeout=self._pacing.contention_timeout_in_seconds):
            return False

        try:
            return self._check_current(regions)
        finally:
            self._capture_lock.release()

    def has_changed(self) -> bool:
        """Whether a meaningful change or loss was recorded."""
        with self._state_lock:
            return self._motion.has_changed()

    def take_moved(self) -> bool:
        """Whether anything was drawn in the window since the last time this was taken."""
        with self._state_lock:
            return self._motion.take_moved()

    def moves_soon(self) -> bool:
        """Whether anything was drawn since then, giving a slow window a moment to draw it."""
        deadline = self._pacing.clock() + LATE_DRAWING_IN_SECONDS
        while not (moved := self.take_moved()) and self._pacing.clock() < deadline:
            if self._pacing.wait(self._wake, self._pacing.interval_in_seconds / 2) or not self._capture_once():
                return True

        return moved

    def only_caret(self, region: Region) -> bool:
        """Require that all motion inside the editor fits a single caret."""
        with self._state_lock:
            return not self._closed and self._motion.only_caret(region)

    def stable_region(self, region: Region, verify: Callable[[], bool]) -> bool:
        """Bracket a fresh control read with two matching samples of its region."""
        if self._has_ended() or not self._capture_lock.acquire(timeout=self._pacing.contention_timeout_in_seconds):
            return False

        try:
            if not self._is_running():
                return False
            before = self._capture_view()
            if not self._record(before) or before is None or self._has_ended() or not verify():
                return False

            after = self._capture_view()
            if not self._record(after) or self._has_ended():
                return False
            selection = Motion(before)
            selection.observe(after)
            return selection.is_current((region,))
        finally:
            self._capture_lock.release()

    def is_lost(self) -> bool:
        """Whether the watch lost its target or ended."""
        with self._state_lock:
            return self._motion.is_lost()

    def _run(self) -> None:
        deadline = self._pacing.clock() + self._pacing.interval_in_seconds
        while self._is_running():
            if _wait_until(deadline, self._pacing, self._wake):
                self._mark_lost()
                return
            if not self._is_running():
                return
            if not self._capture_once():
                return

            current_time = self._pacing.clock()
            deadline = _next_deadline(deadline, self._pacing.interval_in_seconds, current_time)

    def _capture_once(self) -> bool:
        if not self._capture_lock.acquire(timeout=self._pacing.contention_timeout_in_seconds):
            return True

        try:
            if not self._is_running():
                return False

            view = self._capture_view()
            if not self._is_running():
                return False

            return self._record(view)
        finally:
            self._capture_lock.release()

    def _record(self, view: View | None) -> bool:
        should_notify = False
        with self._state_lock:
            if self._closed:
                return False
            was_changed = self._motion.has_changed()
            self._motion.observe(view)
            should_notify = (self._on_visual_change is not None and not was_changed
                             and self._motion.has_changed())
            keep = not self._motion.is_lost()

        if should_notify:
            self._notify_visual_change()

        return keep

    def _notify_visual_change(self) -> None:
        try:
            self._on_visual_change()
        except Exception:  # noqa: BLE001 - a visual revision sink must never break the watch
            return

    def _check_current(self, regions: tuple[Region, ...]) -> bool:
        if self._has_ended():
            return False
        with self._state_lock:
            if self._motion.is_lost():
                return False

        view = self._capture_view()
        if self._has_ended():
            return False

        if not self._record(view):
            return False
        with self._state_lock:
            return not self._closed and self._motion.is_current(regions)

    def _capture_view(self) -> View | None:
        try:
            return self._capture()
        except Exception:  # capture crosses an injected boundary: any failure loses the watch
            return None

    def _has_ended(self) -> bool:
        with self._state_lock:
            if self._closed:
                return True
        if self._is_stopped():
            self._mark_lost()
            return True

        return False

    def _is_running(self) -> bool:
        if self._has_ended():
            return False
        with self._state_lock:
            return not self._motion.is_lost()

    def _is_stopped(self) -> bool:
        try:
            return bool(self._stopped())
        except Exception:  # an authorization check that fails is a stopped watch
            return True

    def _mark_lost(self) -> None:
        with self._state_lock:
            self._motion.observe(None)
