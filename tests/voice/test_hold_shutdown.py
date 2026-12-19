from __future__ import annotations

import threading
import time
from collections.abc import Callable

from runtime.host import hold

WAIT = 2.0


class FakePlatform:
    kCGSessionEventTap = 0
    kCGHeadInsertEventTap = 0
    kCGEventTapOptionListenOnly = 1
    kCGEventFlagsChanged = 12
    kCGEventKeyDown = 10
    kCGEventKeyUp = 11
    kCGKeyboardEventKeycode = 9
    kCGEventTapDisabledByTimeout = -2
    kCGEventTapDisabledByUserInput = -1
    kCFRunLoopCommonModes = 0

    def __init__(self) -> None:
        self.loop = object()
        self.tap = object()
        self.run_calls = 0
        self.stop_calls = 0
        self.run_started = threading.Event()
        self.run_release = threading.Event()

    def CGEventMaskBit(self, kind: int) -> int:
        return 1 << kind

    def CGEventTapCreate(self, *arguments: object) -> object:
        return self.tap

    def CFMachPortCreateRunLoopSource(self, *arguments: object) -> object:
        return object()

    def CFRunLoopGetCurrent(self) -> object:
        return self.loop

    def CFRunLoopAddSource(self, *arguments: object) -> None:
        pass

    def CGEventTapEnable(self, tap: object, enabled: bool) -> None:
        pass

    def CGEventTapIsEnabled(self, tap: object) -> bool:
        return True

    def CFRunLoopRun(self) -> None:
        self.run_calls += 1
        self.run_started.set()
        self.run_release.wait(WAIT)

    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1
        if self.run_started.is_set():
            self.run_release.set()


class NativePlatform(FakePlatform):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[tuple[object, object, Callable[[], None]]] = []
        self.wake_calls = 0

    def CFRunLoopPerformBlock(self, loop: object, mode: object,
                              block: Callable[[], None]) -> None:
        self.blocks.append((loop, mode, block))

    def CFRunLoopWakeUp(self, loop: object) -> None:
        self.wake_calls += 1
        for _, _, block in self.blocks:
            block()

        self.blocks.clear()


class FailedSchedulePlatform(FakePlatform):
    def __init__(self, fail_wake: bool = False) -> None:
        super().__init__()
        self.fail_wake = fail_wake
        self.perform_calls = 0
        self.wake_calls = 0

    def CFRunLoopPerformBlock(self, loop: object, mode: object,
                              block: Callable[[], None]) -> None:
        self.perform_calls += 1
        if not self.fail_wake:
            raise OSError("block scheduling failed")

    def CFRunLoopWakeUp(self, loop: object) -> None:
        self.wake_calls += 1
        raise OSError("wake failed")


class FailingStopPlatform(FakePlatform):
    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1
        raise OSError("stop failed")


class Listener:
    def __init__(self, platform: FakePlatform) -> None:
        self.platform = platform
        self.cancelled = threading.Event()
        self.lost = threading.Event()
        self.stop_loop: Callable[[], None] | None = None
        self.thread = threading.Thread(target=self._listen)

    def _listen(self) -> None:
        hold.listen(
            self.platform,
            lambda kind, keycode, flags, ours: None,
            self.lost.set,
            self._ready,
            self.cancelled.is_set,
        )

    def _ready(self, stop_loop: Callable[[], None]) -> bool:
        def stop() -> None:
            self.cancelled.set()
            stop_loop()

        self.stop_loop = stop
        return True

    def start(self) -> None:
        self.thread.start()
        assert self.platform.run_started.wait(WAIT)

    def stop(self) -> None:
        assert self.stop_loop is not None
        self.stop_loop()

    def join(self) -> None:
        self.thread.join(WAIT)
        assert not self.thread.is_alive()


def test_stop_requested_before_the_loop_begins_never_runs_it() -> None:
    platform = FakePlatform()
    cancelled = threading.Event()
    completed = threading.Event()

    def on_ready(stop_loop: Callable[[], None]) -> bool:
        stopper = threading.Thread(target=stop_loop)
        stopper.start()
        stopper.join(WAIT)
        completed.set()
        return True

    hold.listen(platform, lambda kind, keycode, flags, ours: None,
                lambda: None, on_ready, cancelled.is_set)

    assert completed.is_set() and platform.run_calls == 0


def test_native_stop_schedules_a_block_on_the_loop_and_wakes_it() -> None:
    platform = NativePlatform()
    listener = Listener(platform)
    listener.start()

    listener.stop()
    listener.join()

    assert platform.wake_calls == 1 and platform.stop_calls == 1
    assert platform.blocks == []
    assert platform.run_calls == 1 and not listener.lost.is_set()


def test_owner_stop_calls_the_run_loop_stop_directly() -> None:
    platform = NativePlatform()
    listener = Listener(platform)
    platform.CFRunLoopRun = lambda: listener.stop()

    hold.listen(platform, lambda kind, keycode, flags, ours: None,
                listener.lost.set, listener._ready, listener.cancelled.is_set)

    assert platform.stop_calls == 1 and platform.wake_calls == 0
    assert platform.blocks == [] and not listener.lost.is_set()


def test_fake_without_block_api_stops_directly_once_within_a_bounded_wait() -> None:
    platform = FakePlatform()
    platform.run_release.clear()
    listener = Listener(platform)
    listener.start()

    def ignore_stop(loop: object) -> None:
        platform.stop_calls += 1

    platform.CFRunLoopStop = ignore_stop
    started = time.monotonic()
    listener.stop()
    elapsed = time.monotonic() - started

    platform.run_release.set()
    listener.join()

    assert platform.stop_calls == 1 and elapsed < 0.5


def test_failed_block_scheduling_falls_back_to_a_direct_stop() -> None:
    platform = FailedSchedulePlatform()
    listener = Listener(platform)
    listener.start()

    listener.stop()
    listener.join()

    assert platform.perform_calls == 1 and platform.wake_calls == 0
    assert platform.stop_calls == 1 and not listener.lost.is_set()


def test_failed_wake_falls_back_to_a_direct_stop() -> None:
    platform = FailedSchedulePlatform(fail_wake=True)
    listener = Listener(platform)
    listener.start()

    listener.stop()
    listener.join()

    assert platform.perform_calls == 1 and platform.wake_calls == 1
    assert platform.stop_calls == 1 and not listener.lost.is_set()


def test_a_failing_run_loop_stop_returns_bounded_without_raising() -> None:
    platform = FailingStopPlatform()
    listener = Listener(platform)
    listener.start()

    started = time.monotonic()
    listener.stop()
    elapsed = time.monotonic() - started
    platform.run_release.set()
    listener.join()

    assert platform.stop_calls == 1 and elapsed < 0.5


def test_an_unexpected_loop_end_still_reports_the_tap_lost() -> None:
    platform = FakePlatform()
    platform.CFRunLoopRun = lambda: None
    lost = threading.Event()

    hold.listen(platform, lambda kind, keycode, flags, ours: None,
                lost.set, lambda stop_loop: True, lambda: False)

    assert lost.is_set()
