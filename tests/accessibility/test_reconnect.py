from __future__ import annotations

import threading
import time

from runtime import screencache


class CoordinatedObserver:
    def __init__(self, pid: int, factory: CoordinatedObservers) -> None:
        self.pid = pid
        self.factory = factory
        self.heard = 1
        self.last_at = 0.0
        self.started = 0
        self.stopped = 0

    def start(self) -> bool:
        self.started += 1
        if not self.factory.starts:
            return False
        self.factory.start_calls += 1
        if self.factory.block_reconnect and self.factory.start_calls == 1:
            self.factory.entered.set()
            self.factory.release.wait(2.0)
        return True

    def stop(self) -> None:
        self.stopped += 1

    def on_notification(self, listener) -> None:
        return None


class CoordinatedObservers:
    def __init__(self) -> None:
        self.made: list[CoordinatedObserver] = []
        self.starts = False
        self.block_reconnect = False
        self.start_calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()

    def __call__(self, pid: int) -> CoordinatedObserver:
        observer = CoordinatedObserver(pid, self)
        self.made.append(observer)
        return observer


def wait_for(predicate, timeout_in_seconds: float = 0.2) -> bool:
    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def test_concurrent_lookups_reconnect_a_dead_watch_once() -> None:
    observers = CoordinatedObservers()
    cache = screencache.ScreenCache(make_observer=observers)
    watch = cache.watch(1)
    assert watch.alive is False

    observers.starts = True
    observers.block_reconnect = True
    results: list[object] = []
    first = threading.Thread(target=lambda: results.append(cache.watch(1)))
    second = threading.Thread(target=lambda: results.append(cache.watch(1)))
    try:
        first.start()
        assert observers.entered.wait(1.0)
        second.start()
        wait_for(lambda: len(observers.made) >= 3)
    finally:
        observers.release.set()
        first.join(1.0)
        second.join(1.0)

    assert len(observers.made) == 2
    assert watch.alive is True
    assert results and all(result is watch for result in results)


def test_close_during_reconnect_does_not_leave_an_observer_running() -> None:
    observers = CoordinatedObservers()
    cache = screencache.ScreenCache(make_observer=observers)
    watch = cache.watch(1)
    assert watch.alive is False

    observers.starts = True
    observers.block_reconnect = True
    closed = threading.Event()

    def close() -> None:
        closed.set()
        cache.close()

    lookup = threading.Thread(target=cache.watch, args=(1,))
    closer = threading.Thread(target=close)
    try:
        lookup.start()
        assert observers.entered.wait(1.0)
        closer.start()
        assert closed.wait(1.0)
        time.sleep(0.05)
    finally:
        observers.release.set()
        lookup.join(1.0)
        closer.join(1.0)

    assert watch.alive is False
    assert observers.made[-1].stopped >= 1
