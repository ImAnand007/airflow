from __future__ import annotations

import threading

import pytest

from runtime import ready, screencache
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.desktopstate import (
    DesktopEvent,
    DesktopState,
    NotificationMetadata,
    ObservedNotification,
    RevisionKind,
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class StructuredObserver:
    def __init__(self, pid: int, clock: Clock) -> None:
        self.pid = pid
        self.clock = clock
        self.heard = 0
        self.last_at = 0.0
        self.listeners = []

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        self.listeners.clear()

    def on_notification(self, listener) -> None:
        self.listeners.append(listener)

    def emit(self, name: str, metadata: NotificationMetadata | None = None) -> None:
        self.heard += 1
        self.last_at = self.clock()
        notification = ObservedNotification(self.pid, name, self.last_at, metadata or NotificationMetadata())
        for listener in self.listeners:
            listener(notification)


class StructuredObservers:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.made: list[StructuredObserver] = []

    def __call__(self, pid: int) -> StructuredObserver:
        observer = StructuredObserver(pid, self.clock)
        self.made.append(observer)
        return observer

    def latest(self) -> StructuredObserver:
        return self.made[-1]


def snapshot(window: str = "Notes") -> Snapshot:
    return Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}, window=window)


class InterleavingState(DesktopState):
    def __init__(self, announce: threading.Event, recorded: threading.Event) -> None:
        super().__init__()
        self._announce = announce
        self._recorded = recorded

    def observe_snapshot(self, snapshot: Snapshot) -> tuple[RevisionKind, ...]:
        self._announce.set()
        self._recorded.wait(0.05)
        return super().observe_snapshot(snapshot)


def test_event_arriving_before_the_baseline_capture_never_enters_the_baseline() -> None:
    clock = Clock()
    announce, recorded = threading.Event(), threading.Event()
    state = InterleavingState(announce, recorded)
    observers = StructuredObservers(clock)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock, state=state)
    watch = cache.watch(1)
    mark = watch.mark()
    emitted = []

    def emit_during_store() -> None:
        announce.wait(1.0)
        observers.latest().emit("AXValueChanged", NotificationMetadata(window="Notes"))
        recorded.set()
        emitted.append(1)

    thread = threading.Thread(target=emit_during_store)
    thread.start()
    cache.store(1, snapshot(), mark)
    thread.join(1.0)

    assert emitted == [1]
    assert cache.fresh(1) is None


def windowed_snapshot(window: str = "Notes", handle: str = "w1") -> Snapshot:
    made = snapshot(window)
    made.binding = Binding(window=handle)
    return made


def test_content_event_with_a_raw_title_during_a_read_is_never_reused() -> None:
    clock = Clock()
    observers = StructuredObservers(clock)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock)
    watch = cache.watch(1)
    clean = windowed_snapshot()
    cache.store(1, clean)
    mark = watch.mark()

    observers.latest().emit(
        "AXValueChanged", NotificationMetadata(window="Notes - raw", window_id="w1")
    )
    cache.store(1, clean, mark)

    assert cache.fresh(1) is None


def test_title_only_cached_snapshot_is_invalidated_by_an_event_with_an_exact_id() -> None:
    clock = Clock()
    observers = StructuredObservers(clock)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock)
    snap = snapshot("Notes")
    cache.store(1, snap)

    observers.latest().emit(
        "AXValueChanged", NotificationMetadata(window="Notes", window_id="w1")
    )

    assert cache.fresh(1) is None


def test_a_window_eviction_cannot_make_a_stale_read_fresh_again() -> None:
    clock = Clock()
    state = DesktopState(max_windows_per_process=2)
    observers = StructuredObservers(clock)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock, state=state)
    snap = snapshot("Notes")
    cache.store(1, snap)
    observers.made[0].emit("AXValueChanged", NotificationMetadata(window="Notes"))
    assert cache.fresh(1, "Notes") is None

    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="First"))
    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="Second"))

    assert cache.fresh(1, "Notes") is None


def test_a_process_eviction_cannot_make_a_stale_read_fresh_again() -> None:
    clock = Clock()
    state = DesktopState(max_processes=1)
    observers = StructuredObservers(clock)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock, state=state)
    snap = snapshot("Notes")
    cache.store(1, snap)
    observers.made[0].emit("AXValueChanged", NotificationMetadata(window="Notes"))
    assert cache.fresh(1, "Notes") is None

    state.record(DesktopEvent(2, RevisionKind.CONTENT, window="Other"))

    assert cache.fresh(1, "Notes") is None


class Stream:
    def __init__(self, pid: int, names: tuple[str, ...], on_notification, on_loss) -> None:
        self.pid = pid
        self.names = names
        self.notification = on_notification
        self.loss = on_loss
        self.started = 0
        self.stopped = 0

    def start(self) -> bool:
        self.started += 1
        return True

    def stop(self) -> None:
        self.stopped += 1

    def lose(self) -> None:
        self.loss()


class Streams:
    def __init__(self) -> None:
        self.made: list[Stream] = []

    def __call__(self, pid: int, names: tuple[str, ...], on_notification, on_loss) -> Stream:
        stream = Stream(pid, names, on_notification, on_loss)
        self.made.append(stream)
        return stream


def test_observer_loss_makes_the_watch_deaf_and_invalidates_its_evidence() -> None:
    clock = Clock()
    streams = Streams()

    def observers(pid: int) -> ready.Observer:
        return ready.Observer(pid, make_stream=streams)

    cache = screencache.ScreenCache(make_observer=observers, clock=clock)
    watch = cache.watch(1)
    snap = snapshot("Notes")
    cache.store(1, snap)
    before = cache.capture_structural(1, "Notes")

    streams.made[0].lose()

    assert watch.alive is False
    assert cache.fresh(1) is None
    assert not before.still_matches(cache.state)
    assert watch.revisions("Notes").structural() != (0, 0, 0, 0, 0)


def test_a_silent_native_wait_reports_its_elapsed_time_through_sleep() -> None:
    clock = Clock()
    streams = Streams()

    def make(pid: int) -> ready.Observer:
        return ready.Observer(pid, make_stream=streams, clock=clock)

    watch = screencache.Watch(1, make_observer=make, clock=clock)
    mark = watch.mark()

    said = watch.settle(mark, first_s=0.3, quiet_s=0.06, timeout_s=1.5, sleep=clock.sleep)

    assert said == screencache.SILENT
    assert clock.sleeps
    assert clock.now == pytest.approx(0.3)
    assert sum(clock.sleeps) == pytest.approx(0.3)
