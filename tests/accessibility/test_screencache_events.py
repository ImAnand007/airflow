from __future__ import annotations

import pytest

from runtime import screencache
from runtime.axtree import Snapshot
from runtime.desktopstate import NotificationMetadata, ObservedNotification, RevisionKind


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
    def __init__(
        self,
        pid: int,
        clock: Clock,
        starts: bool = True,
        warned: int = 0,
        scheduled: list[tuple[float, str, NotificationMetadata]] | None = None,
    ) -> None:
        self.pid = pid
        self.clock = clock
        self.starts = starts
        self.started = 0
        self.stops = 0
        self.heard = warned
        self.last_at = 0.0
        self.listeners = []
        self.wait_calls: list[float] = []
        self.scheduled = list(scheduled or [])

    def start(self) -> bool:
        self.started += 1
        return self.starts

    def stop(self) -> None:
        self.stops += 1

    def on_notification(self, listener) -> None:
        self.listeners.append(listener)

    def emit(self, name: str, metadata: NotificationMetadata | None = None, at: float | None = None) -> None:
        self.heard += 1
        self.last_at = self.clock() if at is None else at
        notification = ObservedNotification(self.pid, name, self.last_at, metadata or NotificationMetadata())
        for listener in self.listeners:
            listener(notification)

    def wait_change(self, mark: int, timeout_s: float, stopped=None) -> bool:
        self.wait_calls.append(timeout_s)
        if self.heard > mark:
            return True
        if stopped is not None and stopped():
            return False
        if self.scheduled and self.scheduled[0][0] <= self.clock() + timeout_s:
            at, name, metadata = self.scheduled.pop(0)
            self.clock.now = max(self.clock.now, at)
            self.emit(name, metadata, at=self.clock.now)
            return True
        self.clock.now += timeout_s
        return False


class StructuredObservers:
    def __init__(self, clock: Clock, starts: bool = True, scheduled=None) -> None:
        self.clock = clock
        self.starts = starts
        self.scheduled = scheduled
        self.made: list[StructuredObserver] = []

    def __call__(self, pid: int) -> StructuredObserver:
        observer = StructuredObserver(pid, self.clock, self.starts, scheduled=self.scheduled if not self.made else [])
        self.made.append(observer)
        return observer

    def latest(self) -> StructuredObserver:
        return self.made[-1]


def snapshot(window: str = "Notes") -> Snapshot:
    return Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}, window=window)


def watch_with(clock: Clock, starts: bool = True, scheduled=None):
    observers = StructuredObservers(clock, starts=starts, scheduled=scheduled)
    watch = screencache.Watch(7, make_observer=observers, clock=clock)
    return watch, observers.latest(), observers


def cache_with(clock: Clock | None = None, starts: bool = True):
    clock = clock or Clock()
    observers = StructuredObservers(clock, starts=starts)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock)
    return cache, observers, clock


def test_settle_waits_on_an_observer_event_without_sleep_steps() -> None:
    clock = Clock()
    scheduled = [(0.05, "AXLayoutComplete", NotificationMetadata(role="AXWindow", window="Notes"))]
    watch, observer, _ = watch_with(clock, scheduled=scheduled)
    mark = watch.mark()

    def fail_sleep(seconds: float) -> None:
        raise AssertionError("event-driven settle must not sleep-poll")

    result = watch.settle(mark, sleep=fail_sleep)

    assert result == screencache.QUIET
    assert observer.wait_calls
    assert clock.now == pytest.approx(0.05 + 0.06)


def test_settle_returns_quiet_at_once_when_the_event_is_already_quiet() -> None:
    clock = Clock()
    watch, observer, _ = watch_with(clock)
    mark = watch.mark()
    observer.emit("AXValueChanged", NotificationMetadata(window="Notes"), at=0.0)
    clock.now = 1.0

    def fail_sleep(seconds: float) -> None:
        raise AssertionError("an already quiet event must not be waited for again")

    result = watch.settle(mark, sleep=fail_sleep)

    assert result == screencache.QUIET
    assert observer.wait_calls == []


def test_settle_falls_back_to_silent_when_the_observer_has_no_signal() -> None:
    clock = Clock()
    watch, observer, _ = watch_with(clock)
    mark = watch.mark()

    result = watch.settle(mark, first_s=0.3, sleep=clock.sleep)

    assert result == screencache.SILENT
    assert observer.wait_calls
    assert clock.now == pytest.approx(0.3)
    assert clock.sleeps == []


def test_settle_honors_stop_before_and_during_an_event_wait() -> None:
    clock = Clock()
    watch, observer, _ = watch_with(clock)
    mark = watch.mark()

    assert watch.settle(mark, stopped=lambda: True, sleep=clock.sleep) == screencache.SILENT
    assert observer.wait_calls == [] and clock.now == 0.0

    stop_after_first = [False]

    def stop_soon() -> bool:
        stop_after_first[0] = True
        return stop_after_first[0]

    observer.wait_change = lambda mark, timeout_s, stopped=None: stop_soon()
    result = watch.settle(mark, sleep=clock.sleep, stopped=lambda: stop_after_first[0])

    assert result == screencache.SILENT


def test_structured_visual_animation_keeps_the_cached_ax_tree_fresh() -> None:
    cache, observers, _ = cache_with()
    snap = snapshot()
    cache.store(1, snap)
    observer = observers.made[0]

    observer.emit("AXValueChanged", NotificationMetadata(role="AXProgressIndicator", window="Notes"))

    assert cache.fresh(1) is snap


def test_structured_content_change_invalidates_the_cached_ax_tree() -> None:
    cache, observers, _ = cache_with()
    snap = snapshot()
    cache.store(1, snap)
    observer = observers.made[0]

    observer.emit("AXValueChanged", NotificationMetadata(window="Notes"))

    assert cache.fresh(1) is None


def test_structured_event_for_another_window_does_not_invalidate_this_window() -> None:
    cache, observers, _ = cache_with()
    snap = snapshot("Notes")
    cache.store(1, snap)
    observer = observers.made[0]

    observer.emit("AXValueChanged", NotificationMetadata(window="Other"))

    assert cache.fresh(1, "Notes") is snap


def test_structured_notification_during_the_read_still_makes_it_stale() -> None:
    cache, observers, _ = cache_with()
    watch = cache.watch(1)
    observer = observers.made[0]
    mark = watch.mark()
    observer.emit("AXValueChanged", NotificationMetadata(window="Notes"))

    cache.store(1, snapshot(), mark)

    assert cache.fresh(1) is None


def test_reconnect_after_observer_loss_invalidates_structural_evidence() -> None:
    clock = Clock()
    observers = StructuredObservers(clock, starts=False)
    cache = screencache.ScreenCache(make_observer=observers, clock=clock)
    watch = cache.watch(1)
    assert watch.alive is False

    before = cache.capture_structural(1, "Notes")
    observers.starts = True
    assert watch.reconnect() is True
    assert watch.alive is True
    assert not before.still_matches(cache.state)

    cache.store(1, snapshot())
    assert cache.fresh(1) is not None


def test_stopping_a_live_watch_records_a_loss_and_keeps_old_evidence_stale() -> None:
    clock = Clock()
    cache, observers, _ = cache_with(clock)
    watch = cache.watch(1)
    before = cache.capture_structural(1, "Notes")
    cache.store(1, snapshot())

    watch.stop()

    assert not before.still_matches(cache.state)
    assert cache.fresh(1) is None


def test_observed_resize_and_selection_changes_invalidate_a_stored_read() -> None:
    cache, _, _ = cache_with()
    initial = Snapshot(
        app={"pid": 1, "bundle_id": "com.apple.Notes"},
        window="Notes",
        elements=[_element(frame=[0.0, 0.0, 100.0, 40.0])],
    )
    cache.store(1, initial)
    assert cache.fresh(1) is initial

    cache.observe(Snapshot(initial.app, window="Notes", elements=[_element(frame=[0.0, 0.0, 200.0, 80.0])]))
    assert cache.fresh(1) is None

    cache.store(1, initial)
    cache.observe(Snapshot(
        initial.app,
        window="Notes",
        elements=[_element(frame=[0.0, 0.0, 100.0, 40.0], selected=True)],
    ))
    assert cache.fresh(1) is None


def _element(frame: list[float], selected: bool = False):
    from runtime.axtree import Element

    return Element(
        id=1,
        role="AXButton",
        kind="button",
        label="Done",
        frame=frame,
        selected=selected,
    )


def test_watch_exposes_structural_capture_and_visual_revision() -> None:
    clock = Clock()
    watch, _, _ = watch_with(clock)
    watch.observe(Snapshot(app={"pid": 7, "bundle_id": "com.apple.Notes"}, window="Notes"))
    before = watch.capture_structural("Notes")

    watch.record_visual("Notes")

    assert before.still_matches(watch.state)
    assert watch.revisions("Notes").visual == 1
    assert watch.delta_since(before).unchanged
    assert RevisionKind.VISUAL.value == "visual"
