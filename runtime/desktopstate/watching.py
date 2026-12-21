from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Protocol

from .enums import RevisionKind
from .schema import DesktopRevisions, StructuralDelta, StructuralRevision
from .store import DesktopState
from .tracker import RevisionTracker
from ..snapshot import Snapshot

DEAF = "deaf"
SILENT = "silent"
QUIET = "quiet"
MOVING = "moving"

SLEEP_STEP_S = 0.01


class Observer(Protocol):
    heard: int
    last_at: float

    def start(self) -> bool: ...

    def stop(self) -> None: ...


class MakeObserver(Protocol):
    def __call__(self, pid: int) -> Observer: ...


_default_make_observer: MakeObserver | None = None


def use_observer(make_observer: MakeObserver | None) -> MakeObserver:
    """Select the factory for watches not given one, or restore ready.Observer with None."""
    global _default_make_observer
    previous = _resolve_make_observer(None)
    _default_make_observer = make_observer
    return previous


def _default_observer() -> MakeObserver:
    from .. import ready
    return ready.Observer


def _resolve_make_observer(make_observer: MakeObserver | None) -> MakeObserver:
    if make_observer is not None:
        return make_observer
    return _default_make_observer if _default_make_observer is not None else _default_observer()


class Watch:
    def __init__(self, pid: int, make_observer: MakeObserver | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 state: DesktopState | None = None) -> None:
        self.pid = pid
        self._clock = clock
        self._make_observer = make_observer
        self._tracker = RevisionTracker(pid, state, clock)
        self._lock = threading.RLock()
        self.alive = False
        self._offset = 0
        self._lost = False
        self._had_loss = False
        self._observer = self._new_observer(pid)
        self._tracker.attach(self._observer)
        self._attach_loss(self._observer)
        self._start_observer()

    def _new_observer(self, pid: int) -> Observer:
        return _resolve_make_observer(self._make_observer)(pid)

    def _attach_loss(self, observer: Observer) -> None:
        register = getattr(observer, "on_loss", None)
        if not callable(register):
            return
        try:
            register(lambda: self._observe_loss(observer))
        except Exception:  # noqa: BLE001 - attaching crosses an injected observer boundary
            return

    def _observe_loss(self, observer: Observer) -> None:
        with self._lock:
            if observer is not self._observer:
                return
            self._lost = True
            if not self.alive:
                return
            self.alive = False
            self._tracker.record_connection(False)

    @property
    def state(self) -> DesktopState:
        """The persistent desktop state this watch reports into."""
        return self._tracker.state

    @property
    def is_structured(self) -> bool:
        """Whether this watch receives structured notifications from its observer."""
        return self._tracker.structured

    def _start_observer(self) -> bool:
        observer = self._observer
        try:
            started = bool(observer.start())
        except Exception:  # noqa: BLE001 - a watch that cannot listen is deaf, not an error
            started = False
        with self._lock:
            if started and not self._lost:
                if self._had_loss:
                    self._tracker.record_connection(True)
                    self._had_loss = False
                self.alive = True
                return True
            self.alive = False
            self._had_loss = True
            self._tracker.record_connection(False)
            return False

    def mark(self) -> int:
        """The notification count now, to be taken before an action."""
        with self._lock:
            mark = self._offset + self._observer.heard
            self._tracker.record_mark(mark)
        return mark

    def has_reported(self, mark: int) -> bool:
        """Whether this watch had already heard something at `mark`."""
        return self.alive and mark > self._offset

    def changed_since(self, mark: int) -> bool:
        """Whether any notification arrived after `mark`."""
        return self._offset + self._observer.heard > mark

    def revisions_at(self, mark: int, window: object = None) -> DesktopRevisions:
        """Return the target revisions as they were when `mark` was taken."""
        return self._tracker.revisions_at(mark, window)

    def structural_changed_since(self, mark: int, window: object = None) -> bool:
        """Whether structural notifications for this target arrived after `mark`."""
        if self.is_structured:
            return self._tracker.structural_changed_since(mark, window)
        return self.changed_since(mark)

    def current_revisions(self, window: object = None) -> DesktopRevisions:
        """Return the current target revisions."""
        return self._tracker.revisions(window)

    def settle(self, mark: int, first_s: float = 0.3, quiet_s: float = 0.06,
               timeout_s: float = 1.5, sleep: Callable[[float], None] = time.sleep,
               stopped: Callable[[], bool] | None = None) -> str:
        """Wait until the app has stopped talking and say which way it ended."""
        if not self.alive:
            return DEAF

        if callable(getattr(self._observer, "wait_change", None)):
            return self._settle_events(mark, first_s, quiet_s, timeout_s, sleep, stopped)

        return self._settle_timed(mark, first_s, quiet_s, timeout_s, sleep, stopped)

    def _settle_timed(self, mark: int, first_s: float, quiet_s: float,
                      timeout_s: float, sleep: Callable[[float], None],
                      stopped: Callable[[], bool] | None) -> str:
        start = self._clock()
        deadline = start + max(0.0, timeout_s)
        while True:
            if not self.alive:
                return DEAF
            now = self._clock()
            heard_now = self.changed_since(mark)
            if heard_now and now - self._observer.last_at >= quiet_s:
                return QUIET
            if not heard_now and now - start >= first_s:
                return SILENT
            if now >= deadline:
                return MOVING if heard_now else SILENT
            if stopped is not None and _stopped_safely(stopped):
                return MOVING if heard_now else SILENT

            next_answer = start + first_s if not heard_now else self._observer.last_at + quiet_s
            sleep(min(SLEEP_STEP_S, max(0.0, next_answer - now), deadline - now))

    def _settle_events(self, mark: int, first_s: float, quiet_s: float,
                       timeout_s: float, sleep: Callable[[float], None],
                       stopped: Callable[[], bool] | None) -> str:
        start = self._clock()
        deadline = start + max(0.0, timeout_s)
        while True:
            if not self.alive:
                return DEAF
            now = self._clock()
            heard_now = self.changed_since(mark)
            if heard_now and now - self._observer.last_at >= quiet_s:
                return QUIET
            if not heard_now and now - start >= first_s:
                return SILENT
            if now >= deadline:
                return MOVING if heard_now else SILENT
            if stopped is not None and _stopped_safely(stopped):
                return MOVING if heard_now else SILENT

            target = self._observer.last_at + quiet_s if heard_now else start + first_s
            wait_s = min(max(0.0, target - now), max(0.0, deadline - now))
            if wait_s <= 0:
                sleep(min(SLEEP_STEP_S, max(0.0, deadline - now)))
                continue
            before_clock = now
            wait_mark = self._observer.heard if heard_now else mark - self._offset
            self._wait_change(wait_mark, wait_s, stopped)
            if not self.alive:
                continue
            if stopped is not None and _stopped_safely(stopped):
                continue
            if self._clock() <= before_clock:
                remaining = max(0.0, deadline - self._clock())
                if remaining > 0:
                    sleep(min(wait_s, remaining))

    def _wait_change(self, mark: int, timeout_s: float,
                     stopped: Callable[[], bool] | None) -> bool:
        wait = getattr(self._observer, "wait_change", None)
        try:
            return bool(wait(mark, timeout_s, stopped=stopped))
        except Exception:  # noqa: BLE001 - a failed wait falls back to the timed loop
            return False

    def reconnect(self) -> bool:
        """Replace the observer after a loss and report whether listening resumed."""
        with self._lock:
            if self.alive:
                self._tracker.record_connection(False)
            self.alive = False
            old = self._observer
        old.stop()
        try:
            observer = self._new_observer(self.pid)
        except Exception:  # noqa: BLE001 - a factory that cannot build an observer is still deaf
            self._tracker.record_connection(False)
            return False
        with self._lock:
            self._offset += old.heard + 1
            self._observer = observer
            self._tracker.attach(observer)
            self._attach_loss(observer)
            self._lost = False
            self._had_loss = True
        return self._start_observer()

    def stop(self) -> None:
        """Stop listening to this app; safe to call more than once."""
        with self._lock:
            was_alive = self.alive
            self.alive = False
            self._lost = True
            if was_alive:
                self._tracker.record_connection(False)
            observer = self._observer
        observer.stop()

    def revisions(self, window: object = None, window_id: object | None = None) -> DesktopRevisions:
        """Return current revisions for this process and window."""
        return self._tracker.revisions(window, window_id)

    def capture_structural(self, window: object = None,
                           window_id: object | None = None) -> StructuralRevision:
        """Capture a structural revision token for this app and window."""
        return self._tracker.capture_structural(window, window_id)

    def compare_structural(self, before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
        """Compare two structural tokens."""
        return self._tracker.compare_structural(before, after)

    def delta_since(self, before: StructuralRevision) -> StructuralDelta:
        """Compare a captured token with the current state."""
        return self._tracker.delta_since(before)

    def observe_read(self, snapshot: Snapshot, window: object, mark: int) -> tuple[StructuralRevision, bool]:
        """Register the read after comparing the pre-read mark in one critical section."""
        return self.state.observe_read(snapshot, self.pid, window, self.revisions_at(mark, window))

    def observe(self, snapshot: Snapshot) -> tuple[RevisionKind, ...]:
        """Record observed structural changes from a snapshot."""
        return self._tracker.observe_snapshot(snapshot)

    def record_visual(self, window: object = None, at: float = 0.0,
                      window_id: object | None = None) -> DesktopRevisions:
        """Record a visual-only change without invalidating structural evidence."""
        return self._tracker.record_visual(window, at=at, window_id=window_id)


def _stopped_safely(stopped: Callable[[], bool]) -> bool:
    try:
        return bool(stopped())
    except Exception:  # noqa: BLE001 - a failing stop callback is treated as stopped
        return True
