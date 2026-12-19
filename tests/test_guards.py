from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from runtime.service import Service
from runtime.stop import EscapeWatcher, GuardSet, GuardStop
from runtime.takeover import TakeoverWatcher


class FakeTaps:
    kCGSessionEventTap = kCGHeadInsertEventTap = kCGEventTapOptionListenOnly = kCFRunLoopCommonModes = 0
    kCGEventKeyDown, kCGEventLeftMouseDown, kCGEventRightMouseDown, kCGEventOtherMouseDown = range(4)
    kCGEventScrollWheel, kCGEventMouseMoved, kCGEventLeftMouseDragged = range(4, 7)
    kCGEventRightMouseDragged, kCGEventOtherMouseDragged = range(7, 9)
    kCGEventTapDisabledByTimeout = -2
    kCGEventTapDisabledByUserInput = -1

    def __init__(self, enabled: list[bool], run: Callable[[], None]) -> None:
        self.enabled = iter(enabled)
        self.CFRunLoopRun = run
        self.attempts = 0
        self.tap = object()

    def CGEventMaskBit(self, kind: int) -> int:
        return 1 << kind

    def CGEventTapCreate(self, *arguments: object) -> object:
        self.callback = arguments[-2]
        return self.tap

    def CFMachPortCreateRunLoopSource(self, *arguments: object) -> object:
        return object()

    def CFRunLoopGetCurrent(self) -> object:
        return self

    def CFRunLoopAddSource(self, *arguments: object) -> None:
        assert arguments[0] is self

    def CGEventTapEnable(self, tap: object, enabled: bool) -> None:
        assert tap is self.tap and enabled
        self.attempts += 1

    def CGEventTapIsEnabled(self, tap: object) -> bool:
        assert tap is self.tap
        return next(self.enabled)


@pytest.fixture(params=[EscapeWatcher, TakeoverWatcher])
def watcher(request: pytest.FixtureRequest) -> EscapeWatcher | TakeoverWatcher:
    guard = request.param(GuardStop())
    if isinstance(guard, TakeoverWatcher):
        guard._release = lambda: 0

    return guard


def test_disabled_callbacks_verify_reactivation_before_continuing(watcher: EscapeWatcher | TakeoverWatcher) -> None:
    def run() -> None:
        platform.callback(None, platform.kCGEventTapDisabledByTimeout, None, None)
        assert platform.attempts == 2 and watcher.is_healthy and not watcher.stop.is_set()

        platform.callback(None, platform.kCGEventTapDisabledByUserInput, None, None)
        assert platform.attempts == 3 and not watcher.is_healthy and watcher.stop.is_set()

    platform = FakeTaps([True, True, False], run)
    watcher._run(platform)


def test_a_disabled_initial_tap_never_enters_the_loop(watcher: EscapeWatcher | TakeoverWatcher) -> None:
    platform = FakeTaps([False], lambda: pytest.fail("disabled tap entered the loop"))
    watcher._run(platform)

    assert platform.attempts == 1 and not watcher.is_healthy and watcher.stop.is_set()


def test_loop_exit_stops_even_after_a_command_reset(watcher: EscapeWatcher | TakeoverWatcher) -> None:
    def run() -> None:
        assert watcher.is_healthy and not watcher.stop.is_set()

    watcher._run(FakeTaps([True], run))
    watcher.stop.clear()

    assert not watcher.is_healthy and watcher.stop.is_set()


def test_loop_failure_stops_immediately(watcher: EscapeWatcher | TakeoverWatcher) -> None:
    def fail() -> None:
        raise RuntimeError("loop exited")

    with pytest.raises(RuntimeError, match="loop exited"):
        watcher._run(FakeTaps([True], fail))

    assert not watcher.is_healthy and watcher.stop.is_set()


def test_failed_recovery_releases_owned_inputs_only_once() -> None:
    class Watcher(TakeoverWatcher):
        @staticmethod
        def _legacy_release_if_unowned() -> None:
            pytest.fail("unexpected platform access")

    watcher = Watcher(GuardStop())
    releases: list[bool] = []
    watcher._release = lambda: releases.append(watcher.stop.is_set()) or 0

    def disable() -> None:
        platform.callback(None, platform.kCGEventTapDisabledByTimeout, None, None)

    platform = FakeTaps([True, False], disable)
    watcher._run(platform)

    assert releases == [True]


class FakeWatcher:
    is_healthy = True


@pytest.fixture
def guards() -> Iterator[GuardSet]:
    previous, Service._guards = Service._guards, None
    try:
        yield GuardSet(GuardStop(), FakeWatcher(), FakeWatcher())
    finally:
        Service._guards = previous


def test_cached_build_rejects_missing_and_lost_guards(guards: GuardSet) -> None:
    service = Service(overlay=False)
    service._built = True
    service.stop_flag = guards.stop
    assert not service._is_guarded()

    with pytest.raises(PermissionError):
        service.build()

    Service._guards = guards
    service.build()
    guards.escape.is_healthy = False

    with pytest.raises(PermissionError):
        service.build()


def test_two_services_share_one_installation(guards: GuardSet) -> None:
    started, resume = Event(), Event()

    class First(Service):
        def _new_guards(self) -> GuardSet:
            started.set()
            assert resume.wait(2)
            return guards

    class Second(Service):
        def _new_guards(self) -> GuardSet:
            pytest.fail("duplicate installation")

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(First(overlay=False)._install_guards)
        assert started.wait(2)
        second = workers.submit(Second(overlay=False)._install_guards)
        resume.set()

        assert first.result()[0] is second.result()[0] is guards.stop
