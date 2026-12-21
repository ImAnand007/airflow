from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .desktopstate import RevisionKind, StructuralDelta, StructuralRevision
from .desktopstate.schema import DesktopRevisions, normalize_window
from .desktopstate.store import DesktopState
from .desktopstate.watching import (
    DEAF,
    MOVING,
    QUIET,
    SILENT,
    SLEEP_STEP_S,
    MakeObserver,
    Observer,
    Watch,
    use_observer,
)
from .snapshot import Snapshot

__all__ = [
    "DEAF",
    "MOVING",
    "QUIET",
    "SILENT",
    "SLEEP_STEP_S",
    "MakeObserver",
    "Observer",
    "ScreenCache",
    "StoredRead",
    "Watch",
    "use_observer",
]


@dataclass(frozen=True, slots=True)
class StoredRead:
    snapshot: Snapshot
    stored_at: float
    mark: int
    baseline: DesktopRevisions | None = None
    stale: bool = False


class ScreenCache:
    def __init__(self, max_age_s: float = 1.5, max_watches: int = 3,
                 make_observer: MakeObserver | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 state: DesktopState | None = None) -> None:
        self._max_age_in_seconds = max_age_s
        self._max_watches = max(1, max_watches)
        self._make_observer = make_observer
        self._clock = clock
        self._state = state if state is not None else DesktopState()
        self._lock = threading.Lock()
        self._watches: dict[int, Watch] = {}
        self._stored: dict[int, StoredRead] = {}
        self._epoch = 0

    @property
    def state(self) -> DesktopState:
        """The persistent desktop revisions used by this cache."""
        return self._state

    def watch(self, pid: int) -> Watch:
        """The watch for this app, made and started on first use."""
        with self._lock:
            existing = self._watches.get(pid)
            if existing is not None:
                self._touch(pid)
                if existing.alive:
                    return existing
                self._stored.pop(pid, None)
                existing.reconnect()
                return existing
            epoch = self._epoch

        made = Watch(pid, make_observer=self._make_observer, clock=self._clock, state=self._state)
        stopped: list[Watch] = []

        with self._lock:
            if self._epoch != epoch:
                stopped.append(made)
                kept = made
            else:
                existing = self._watches.get(pid)
                if existing is not None:
                    stopped.append(made)
                    kept = existing
                    self._touch(pid)
                else:
                    self._watches[pid] = made
                    kept = made
                    stopped.extend(self._evict_over_limit())

        self._stop_watches(stopped)

        return kept

    def store(self, pid: int, snapshot: Snapshot, mark: int | None = None,
              read_at: float | None = None) -> None:
        """Keep this read until a structural change invalidates its app target."""
        watch = self.watch(pid)
        mark = watch.mark() if mark is None else mark
        at = self._clock() if read_at is None else read_at
        window = normalize_window(snapshot.window)
        event_stale = watch.structural_changed_since(mark, window) if watch.is_structured else False
        self._state.observe_snapshot(snapshot)
        baseline = watch.current_revisions(window) if watch.is_structured else None

        with self._lock:
            if self._watches.get(pid) is not watch:
                return
            self._touch(pid)
            self._stored[pid] = StoredRead(snapshot, at, mark, baseline, event_stale)

    def fresh(self, pid: int, window: str | None = None) -> Snapshot | None:
        """The stored read of this app, or None when it may already be out of date."""
        with self._lock:
            watch = self._watches.get(pid)
            stored = self._stored.get(pid)
            if watch is None or stored is None or not watch.alive:
                return None
            self._touch(pid)

        if stored.stale or not self._is_structurally_current(pid, watch, stored):
            return None
        if self._clock() - stored.stored_at > self._max_age_in_seconds:
            return None
        if window is not None and stored.snapshot.window != window:
            return None

        return stored.snapshot

    def _is_structurally_current(self, pid: int, watch: Watch, stored: StoredRead) -> bool:
        window = normalize_window(stored.snapshot.window)
        if not watch.is_structured:
            return not watch.changed_since(stored.mark)
        if stored.baseline is None:
            return not watch.structural_changed_since(stored.mark, window)
        current = self._state.revisions(pid, window)
        return current.structural() == stored.baseline.structural()

    def revisions(self, pid: int, window: str | None = None) -> DesktopRevisions:
        """Return current revisions for an app and window."""
        return self._state.revisions(pid, window)

    def capture_structural(self, pid: int, window: str | None = None) -> StructuralRevision:
        """Capture a structural revision token at an action boundary."""
        return self._state.capture_structural(pid, window)

    def compare_structural(self, before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
        """Compare two structural revision tokens."""
        return self._state.compare_structural(before, after)

    def delta_since(self, before: StructuralRevision) -> StructuralDelta:
        """Compare a captured token with the current state."""
        return self._state.delta_since(before)

    def observe(self, snapshot: Snapshot) -> tuple[RevisionKind, ...]:
        """Record observed structural changes from a snapshot."""
        return self._state.observe_snapshot(snapshot)

    def record_visual(self, pid: int, window: str | None = None, at: float = 0.0) -> DesktopRevisions:
        """Record a visual-only change for an app and window."""
        return self._state.record_visual(pid, window, at=at)

    def forget(self, pid: int | None = None) -> None:
        """Drop one app's stored read, or every stored read."""
        with self._lock:
            if pid is None:
                self._stored.clear()
                return
            self._stored.pop(pid, None)

    def close(self) -> None:
        """Stop every observer and forget every stored read."""
        with self._lock:
            self._epoch += 1
            stopped = list(self._watches.values())
            self._watches.clear()
            self._stored.clear()

        self._stop_watches(stopped)

    def _touch(self, pid: int) -> None:
        watch = self._watches.pop(pid, None)
        if watch is not None:
            self._watches[pid] = watch

    def _evict_over_limit(self) -> list[Watch]:
        evicted: list[Watch] = []
        while len(self._watches) > self._max_watches:
            pid = next(iter(self._watches))
            evicted.append(self._watches.pop(pid))
            self._stored.pop(pid, None)

        return evicted

    @staticmethod
    def _stop_watches(watches: list[Watch]) -> None:
        for watch in watches:
            watch.stop()
