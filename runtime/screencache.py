from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from runtime import ready
from runtime.snapshot import Snapshot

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


_default_make_observer: MakeObserver = ready.Observer


def use_observer(make_observer: MakeObserver | None) -> MakeObserver:
    """Select the factory for watches not given one, or restore ready.Observer with None.

    Args:
        make_observer: Factory for new observers, or None for ready.Observer.

    Returns:
        The factory that was selected before this call.
    """
    global _default_make_observer
    previous = _default_make_observer
    _default_make_observer = ready.Observer if make_observer is None else make_observer
    return previous


def _resolve_make_observer(make_observer: MakeObserver | None) -> MakeObserver:
    if make_observer is not None:
        return make_observer
    return _default_make_observer


@dataclass(frozen=True, slots=True)
class StoredRead:
    snapshot: Snapshot
    stored_at: float
    mark: int


class Watch:
    def __init__(self, pid: int, make_observer: MakeObserver | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.pid = pid
        self._clock = clock
        self._observer = _resolve_make_observer(make_observer)(pid)
        self.alive = self._start_observer()

    def _start_observer(self) -> bool:
        try:
            return bool(self._observer.start())
        except Exception:  # noqa: BLE001 - a watch that cannot listen is deaf, it is not an error
            return False

    def mark(self) -> int:
        """The notification count now, to be taken before an action."""
        return self._observer.heard

    def has_reported(self, mark: int) -> bool:
        """Whether this watch had already heard something at `mark`: a watch that never reported
        anything proves nothing about the screen (runtime/reuse.py, runtime/localdraft.py)."""
        return self.alive and mark > 0

    def changed_since(self, mark: int) -> bool:
        """Whether any notification arrived after `mark`."""
        return self._observer.heard > mark

    def settle(self, mark: int, first_s: float = 0.3, quiet_s: float = 0.06,
               timeout_s: float = 1.5, sleep: Callable[[float], None] = time.sleep) -> str:
        """Wait until the app has stopped talking and say which way it ended.

        Args:
            mark: the count from `mark`, taken before the action.
            first_s: how long to listen before calling an app that said nothing silent.
            quiet_s: how long without a notification counts as quiet.
            timeout_s: the longest wait while notifications keep arriving.
            sleep: the wait, injectable so a test can drive a fake clock.

        Returns:
            DEAF, SILENT, QUIET or MOVING.
        """
        if not self.alive:
            return DEAF

        start = self._clock()
        deadline = start + max(0.0, timeout_s)
        while True:
            now = self._clock()
            heard_now = self.changed_since(mark)
            if heard_now and now - self._observer.last_at >= quiet_s:
                return QUIET
            if not heard_now and now - start >= first_s:
                return SILENT
            if now >= deadline:
                return MOVING if heard_now else SILENT

            next_answer = start + first_s if not heard_now else self._observer.last_at + quiet_s
            sleep(min(SLEEP_STEP_S, max(0.0, next_answer - now), deadline - now))

    def stop(self) -> None:
        """Stop listening to this app; safe to call more than once."""
        self.alive = False
        self._observer.stop()


class ScreenCache:
    def __init__(self, max_age_s: float = 1.5, max_watches: int = 3,
                 make_observer: MakeObserver | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._max_age_in_seconds = max_age_s
        self._max_watches = max(1, max_watches)
        self._make_observer = make_observer
        self._clock = clock
        self._lock = threading.Lock()
        self._watches: dict[int, Watch] = {}
        self._stored: dict[int, StoredRead] = {}

    def watch(self, pid: int) -> Watch:
        """The watch for this app, made and started on first use."""
        with self._lock:
            existing = self._watches.get(pid)
            if existing is not None:
                self._touch(pid)
                return existing

        made = Watch(pid, make_observer=self._make_observer, clock=self._clock)
        stopped: list[Watch] = []

        with self._lock:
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

    def store(self, pid: int, snapshot: Snapshot, mark: int | None = None, read_at: float | None = None) -> None:
        """Keep this read until the app says something changed.

        Args:
            pid: The app that was read.
            snapshot: The read.
            mark: The watch's count taken before the read began, so that what the app said while
                it was being read makes it stale; the count now when not given.
            read_at: The clock when the read began, so that its age counts the time it took; now
                when not given.
        """
        watch = self.watch(pid)
        mark = watch.mark() if mark is None else mark
        at = self._clock() if read_at is None else read_at

        with self._lock:
            if self._watches.get(pid) is not watch:
                return          # another thread evicted this app while the watch was made
            self._touch(pid)
            self._stored[pid] = StoredRead(snapshot=snapshot, stored_at=at, mark=mark)

    def fresh(self, pid: int, window: str | None = None) -> Snapshot | None:
        """The stored read of this app, or None when it may already be out of date."""
        with self._lock:
            watch = self._watches.get(pid)
            stored = self._stored.get(pid)
            if watch is None or stored is None or not watch.alive:
                return None
            self._touch(pid)

        if watch.changed_since(stored.mark):
            return None

        if self._clock() - stored.stored_at > self._max_age_in_seconds:
            return None

        if window is not None and stored.snapshot.window != window:
            return None

        return stored.snapshot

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
