"""The screen cache and its watches: fake observers, a fake clock and fake snapshots only."""
import threading

import pytest

from runtime import screencache
from runtime.axtree import Snapshot


class Clock:
    """A monotonic clock that moves only when someone sleeps, and can run a hook each step."""

    def __init__(self, hook=None):
        self.now = 0.0
        self.hook = hook
        self.steps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        assert 0 < seconds <= screencache.SLEEP_STEP_S
        self.steps.append(seconds)
        self.now += seconds
        if self.hook is not None:
            self.hook()


class FakeObserver:
    def __init__(self, pid, clock, starts=True, raises=False):
        self.pid = pid
        self.clock = clock
        self.starts = starts
        self.raises = raises
        self.started = 0
        self.heard = 0
        self.last_at = 0.0
        self.stops = 0

    def start(self):
        if self.raises:
            raise RuntimeError("no accessibility permission")
        self.started += 1
        return self.starts

    def stop(self):
        self.stops += 1

    def hear(self):
        self.heard += 1
        self.last_at = self.clock()


class Observers:
    """The make_observer a test drives: every fake it made is kept in `.made`."""

    def __init__(self, clock, starts=True, raises=False):
        self.clock = clock
        self.starts = starts
        self.raises = raises
        self.made = []

    def __call__(self, pid):
        observer = FakeObserver(pid, self.clock, starts=self.starts, raises=self.raises)
        self.made.append(observer)
        return observer

    def latest(self):
        return self.made[-1]


def snapshot(window="Notas"):
    return Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}, window=window)


def watch_with(clock=None, starts=True, raises=False):
    clock = clock or Clock()
    observers = Observers(clock, starts=starts, raises=raises)
    watch = screencache.Watch(7, make_observer=observers, clock=clock)
    return watch, observers.latest()


def cache_with(clock=None, starts=True, raises=False, max_watches=3, max_age_s=1.5):
    clock = clock or Clock()
    observers = Observers(clock, starts=starts, raises=raises)
    cache = screencache.ScreenCache(max_age_s=max_age_s, max_watches=max_watches,
                                    make_observer=observers, clock=clock)
    return cache, observers


# --- Watch: settle --------------------------------------------------------------------------

def test_a_deaf_watch_answers_deaf_at_once():
    clock = Clock()
    watch, observer = watch_with(clock, starts=False)

    assert watch.alive is False
    assert watch.settle(watch.mark(), sleep=clock.sleep) == screencache.DEAF
    assert clock.now == 0.0 and clock.steps == []


def test_an_observer_that_raises_in_start_makes_a_deaf_watch():
    clock = Clock()
    watch, observer = watch_with(clock, raises=True)

    assert watch.alive is False
    assert watch.settle(watch.mark(), sleep=clock.sleep) == screencache.DEAF
    assert clock.now == 0.0


def test_a_stopped_watch_is_deaf():
    watch, observer = watch_with()

    watch.stop()
    watch.stop()

    assert observer.stops == 2
    assert watch.alive is False
    assert watch.settle(0) == screencache.DEAF


def test_silent_when_nothing_arrives_before_first_s():
    clock = Clock()
    watch, observer = watch_with(clock)

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.SILENT
    assert observer.heard == 0
    assert 0.3 <= clock.now <= 0.31          # first_s, in steps of at most 10 ms
    assert len(clock.steps) == 30
    assert max(clock.steps) <= 0.01


def test_quiet_when_a_notification_arrived_and_then_nothing():
    clock = Clock()
    watch, observer = watch_with(clock)

    def announce_once():
        if clock.now >= 0.05 and observer.heard == 0:
            observer.hear()

    clock.hook = announce_once

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.QUIET
    assert observer.heard == 1
    assert observer.last_at == pytest.approx(0.05)
    assert 0.11 <= clock.now <= 0.12         # last notification plus quiet_s, within one step


def test_quiet_is_measured_from_the_last_notification():
    clock = Clock()
    watch, observer = watch_with(clock)

    def two_notifications():
        if clock.now >= 0.02 and observer.heard == 0:
            observer.hear()
        if clock.now >= 0.05 and observer.heard == 1:
            observer.hear()

    clock.hook = two_notifications

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.QUIET
    assert observer.heard == 2
    assert observer.last_at == pytest.approx(0.05)
    assert 0.11 <= clock.now <= 0.12         # quiet from 0.05, not from 0.02


def test_moving_while_notifications_keep_arriving():
    clock = Clock()
    watch, observer = watch_with(clock)

    def keep_talking():
        if clock.now <= 1.5:
            observer.hear()

    clock.hook = keep_talking

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.MOVING
    assert observer.heard > 10
    assert 1.5 <= clock.now <= 1.51          # timeout_s, not longer than one step past it


def test_a_stream_that_stops_well_before_the_timeout_is_quiet():
    clock = Clock()
    watch, observer = watch_with(clock)

    def talk_for_half_a_second():
        if clock.now <= 0.5:
            observer.hear()

    clock.hook = talk_for_half_a_second

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.QUIET
    assert clock.now >= observer.last_at + 0.06
    assert clock.now <= observer.last_at + 0.07
    assert clock.now < 1.5


def test_a_mark_taken_before_the_action_only_moves_with_later_notifications():
    clock = Clock()
    watch, observer = watch_with(clock)

    mark = watch.mark()

    assert not watch.changed_since(mark)
    observer.hear()
    assert watch.changed_since(mark)
    assert not watch.changed_since(watch.mark())


def test_a_notification_before_the_mark_does_not_count():
    clock = Clock()
    watch, observer = watch_with(clock)
    observer.hear()

    result = watch.settle(watch.mark(), sleep=clock.sleep)

    assert result == screencache.SILENT
    assert 0.3 <= clock.now <= 0.31


def test_settle_never_sleeps_more_than_ten_milliseconds():
    clock = Clock()
    watch, observer = watch_with(clock)
    watch.settle(watch.mark(), sleep=clock.sleep)

    assert clock.steps and max(clock.steps) <= 0.01


# --- ScreenCache: storing and asking --------------------------------------------------------

def test_a_stored_read_comes_back_while_nothing_changes():
    cache, observers = cache_with()
    snap = snapshot()

    cache.store(1, snap)

    assert cache.fresh(1) is snap
    assert [observer.pid for observer in observers.made] == [1]


def test_store_creates_the_watch_through_watch():
    cache, observers = cache_with()

    cache.store(1, snapshot())

    assert observers.made[0].started == 1
    assert cache.watch(1) is cache.watch(1)
    assert cache.watch(1).alive is True
    assert len(observers.made) == 1


def test_an_app_that_was_never_stored_has_nothing_fresh():
    cache, observers = cache_with()

    assert cache.fresh(1) is None
    cache.watch(1)
    assert cache.fresh(1) is None
    assert len(observers.made) == 1


def test_a_notification_after_the_store_makes_it_stale():
    cache, observers = cache_with()
    cache.store(1, snapshot())

    observers.latest().hear()

    assert cache.fresh(1) is None


def test_a_notification_before_the_store_does_not_make_it_stale():
    cache, observers = cache_with()
    cache.watch(1)
    observers.latest().hear()

    cache.store(1, snapshot())

    assert cache.fresh(1) is not None


def test_storing_again_after_a_change_is_fresh_again():
    cache, observers = cache_with()
    cache.store(1, snapshot())
    observers.latest().hear()
    again = snapshot()

    cache.store(1, again)

    assert cache.fresh(1) is again


def test_a_deaf_watch_never_answers_from_memory():
    cache, observers = cache_with(starts=False)

    cache.store(1, snapshot())

    assert cache.fresh(1) is None


def test_a_watch_that_could_not_start_never_answers_from_memory():
    cache, observers = cache_with(raises=True)

    cache.store(1, snapshot())

    assert cache.fresh(1) is None


def test_a_read_exactly_max_age_old_is_still_fresh_and_one_step_older_is_not():
    clock = Clock()
    cache, observers = cache_with(clock)
    snap = snapshot()
    cache.store(1, snap)

    clock.now = 1.5
    assert cache.fresh(1) is snap

    clock.now = 1.51
    assert cache.fresh(1) is None


def test_a_read_is_as_old_as_the_moment_it_began():
    clock = Clock()
    cache, observers = cache_with(clock)
    snap = snapshot()
    clock.now = 1.0                                # the read took a second

    cache.store(1, snap, read_at=0.0)

    clock.now = 1.5
    assert cache.fresh(1) is snap
    clock.now = 1.51
    assert cache.fresh(1) is None


def test_a_window_mismatch_is_not_fresh():
    cache, observers = cache_with()
    snap = snapshot(window="Notas")
    cache.store(1, snap)

    assert cache.fresh(1, "Notas") is snap
    assert cache.fresh(1, "Otra ventana") is None
    assert cache.fresh(1) is snap


# --- ScreenCache: the limit of watches ------------------------------------------------------

def test_the_oldest_app_is_evicted_and_its_read_forgotten():
    cache, observers = cache_with(max_watches=3)
    for pid in (1, 2, 3):
        cache.store(pid, snapshot())

    cache.store(4, snapshot())

    assert observers.made[0].pid == 1 and observers.made[0].stops == 1
    assert cache.fresh(1) is None
    assert cache.fresh(2) is not None
    assert cache.fresh(3) is not None
    assert cache.fresh(4) is not None


def test_reading_an_app_keeps_it_from_being_evicted():
    cache, observers = cache_with(max_watches=3)
    for pid in (1, 2, 3):
        cache.store(pid, snapshot())

    assert cache.fresh(1) is not None
    cache.store(4, snapshot())

    assert observers.made[1].pid == 2 and observers.made[1].stops == 1
    assert cache.fresh(1) is not None
    assert cache.fresh(2) is None


def test_storing_an_app_again_keeps_it_from_being_evicted():
    cache, observers = cache_with(max_watches=3)
    for pid in (1, 2, 3):
        cache.store(pid, snapshot())
    cache.store(1, snapshot())

    cache.store(4, snapshot())

    assert observers.made[1].pid == 2 and observers.made[1].stops == 1
    assert cache.fresh(1) is not None


def test_an_evicted_app_starts_a_new_watch_when_it_comes_back():
    cache, observers = cache_with(max_watches=1)
    cache.store(1, snapshot())
    cache.store(2, snapshot())

    cache.store(1, snapshot())

    assert len(observers.made) == 3
    assert observers.made[2].pid == 1 and observers.made[2].stops == 0
    assert cache.fresh(1) is not None
    assert cache.fresh(2) is None


# --- ScreenCache: forgetting and closing ----------------------------------------------------

def test_forget_drops_one_stored_read_and_keeps_the_watch():
    cache, observers = cache_with()
    cache.store(1, snapshot())
    cache.store(2, snapshot())

    cache.forget(1)

    assert cache.fresh(1) is None
    assert cache.fresh(2) is not None
    assert observers.made[0].stops == 0

    cache.store(1, snapshot())
    assert cache.fresh(1) is not None


def test_forget_without_an_app_drops_every_read_and_keeps_the_watches():
    cache, observers = cache_with()
    cache.store(1, snapshot())
    cache.store(2, snapshot())

    cache.forget()

    assert cache.fresh(1) is None and cache.fresh(2) is None
    assert [observer.stops for observer in observers.made] == [0, 0]


def test_close_stops_every_observer_and_forgets_everything():
    cache, observers = cache_with()
    cache.store(1, snapshot())
    cache.store(2, snapshot())

    cache.close()

    assert [observer.stops for observer in observers.made] == [1, 1]
    assert cache.fresh(1) is None and cache.fresh(2) is None


# --- ScreenCache: several threads -----------------------------------------------------------

def test_a_slow_observer_does_not_block_another_app():
    clock = Clock()
    entered = threading.Event()
    release = threading.Event()

    class SlowObservers:
        def __init__(self):
            self.made = []

        def __call__(self, pid):
            if pid == 1:
                entered.set()
                release.wait(1.0)
            observer = FakeObserver(pid, clock)
            self.made.append(observer)
            return observer

    cache = screencache.ScreenCache(make_observer=SlowObservers(), clock=clock)
    slow = threading.Thread(target=cache.watch, args=(1,))
    other = threading.Thread(target=cache.watch, args=(2,))

    slow.start()
    assert entered.wait(1.0)
    other.start()
    other.join(1.0)
    finished = not other.is_alive()
    release.set()
    slow.join(1.0)

    assert finished


# --- Selecting the observer factory --------------------------------------------------------

def test_a_watch_without_a_factory_uses_the_selected_observer_factory():
    clock = Clock()
    observers = Observers(clock)
    previous = screencache.use_observer(observers)
    try:
        watch = screencache.Watch(7, clock=clock)
    finally:
        screencache.use_observer(previous)

    assert watch.alive is True
    assert [observer.pid for observer in observers.made] == [7]


def test_a_screen_cache_without_a_factory_uses_the_selected_observer_factory():
    clock = Clock()
    observers = Observers(clock)
    previous = screencache.use_observer(observers)
    try:
        cache = screencache.ScreenCache(clock=clock)
        cache.store(1, snapshot())
    finally:
        screencache.use_observer(previous)

    assert [observer.pid for observer in observers.made] == [1]
    assert cache.fresh(1) is not None


def test_an_explicit_factory_wins_over_the_selected_observer_factory():
    clock = Clock()
    selected = Observers(clock)
    explicit = Observers(clock)
    previous = screencache.use_observer(selected)
    try:
        cache = screencache.ScreenCache(make_observer=explicit, clock=clock)
        cache.store(1, snapshot())
    finally:
        screencache.use_observer(previous)

    assert [observer.pid for observer in explicit.made] == [1]
    assert selected.made == []


def test_the_selected_factory_is_read_when_a_watch_is_made():
    clock = Clock()
    first = Observers(clock)
    second = Observers(clock)
    previous = screencache.use_observer(first)
    try:
        cache = screencache.ScreenCache(clock=clock)
        screencache.use_observer(second)
        cache.store(1, snapshot())
    finally:
        screencache.use_observer(previous)

    assert first.made == []
    assert [observer.pid for observer in second.made] == [1]
