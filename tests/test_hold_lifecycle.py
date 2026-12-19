from __future__ import annotations

import threading
from collections.abc import Callable

from runtime.activation import HoldKey
from runtime.holdstate import HoldPress
from runtime.host import hold

WAIT = 2.0


class BlockingBridge:
    def __init__(self, stop_ends_loop: bool = True) -> None:
        self.stop_ends_loop = stop_ends_loop
        self.dispatch: Callable[[str, int, int, bool], None] | None = None
        self.on_lost: Callable[[], None] | None = None
        self.finish = threading.Event()
        self.release = threading.Event()
        self.exited = threading.Event()
        self.stop_calls = 0

    def run(self, on_event: Callable[[str, int, int, bool], None],
            on_lost: Callable[[], None], on_ready: Callable[[Callable[[], None]], bool],
            is_cancelled: Callable[[], bool]) -> None:
        self.dispatch = on_event
        self.on_lost = on_lost
        if is_cancelled() or not on_ready(self._stop_loop):
            return

        try:
            if self.stop_ends_loop:
                self.finish.wait(WAIT)
            else:
                self.release.wait(WAIT)
        finally:
            self.exited.set()

    def _stop_loop(self) -> None:
        self.stop_calls += 1
        if self.stop_ends_loop:
            self.finish.set()


class StopBeforeRunPlatform:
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
        self.run_calls = 0
        self.stop_calls = 0

    def CGEventMaskBit(self, kind: int) -> int:
        return 1 << kind

    def CGEventTapCreate(self, *arguments: object) -> object:
        return object()

    def CFMachPortCreateRunLoopSource(self, *arguments: object) -> object:
        return object()

    def CFRunLoopGetCurrent(self) -> object:
        return self

    def CFRunLoopAddSource(self, *arguments: object) -> None:
        pass

    def CGEventTapEnable(self, tap: object, enabled: bool) -> None:
        pass

    def CGEventTapIsEnabled(self, tap: object) -> bool:
        return True

    def CFRunLoopRun(self) -> None:
        self.run_calls += 1
        raise AssertionError("the run loop started after stop was requested")

    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1


class BlockingRunLoopPlatform(StopBeforeRunPlatform):
    def __init__(self) -> None:
        super().__init__()
        self.run_started = threading.Event()
        self.run_stopped = threading.Event()

    def CFRunLoopRun(self) -> None:
        self.run_calls += 1
        self.run_started.set()
        assert self.run_stopped.wait(WAIT)

    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1
        if self.run_started.is_set():
            self.run_stopped.set()


def assert_callback_does_not_hold_the_lock(key: HoldKey,
                                           trigger: Callable[[], None]) -> None:
    reading = threading.Event()
    read_done = threading.Event()
    observed: list[HoldPress | None] = []

    def on_down() -> None:
        reading.set()
        assert read_done.wait(WAIT)

    def read_press() -> None:
        assert reading.wait(WAIT)
        observed.append(key.current_press)
        read_done.set()

    key.on_down = on_down
    reader = threading.Thread(target=read_press)
    reader.start()
    try:
        trigger()
    finally:
        reader.join(WAIT)
    assert not reader.is_alive()
    assert observed == [key.current_press]


def test_manual_handle_runs_callbacks_without_holding_the_lock() -> None:
    key = HoldKey("right_option")

    assert_callback_does_not_hold_the_lock(
        key, lambda: key.handle("flags", key.keycode, key.mask))

    assert key.held and key.current_press is not None


def test_dispatched_handle_runs_callbacks_without_holding_the_lock() -> None:
    bridge = BlockingBridge()
    key = HoldKey("right_option", bridge=bridge)
    assert key.start() is True

    try:
        assert bridge.dispatch is not None
        assert_callback_does_not_hold_the_lock(
            key, lambda: bridge.dispatch("flags", key.keycode, key.mask, False))
        assert key.held
    finally:
        key.stop()

    assert bridge.exited.wait(WAIT)


def test_stop_cancels_the_press_releases_the_key_and_ignores_later_events() -> None:
    calls: list[str] = []
    bridge = BlockingBridge()
    key = HoldKey("right_option", on_down=lambda: calls.append("down"),
                  on_up=lambda: calls.append("up"), bridge=bridge)
    assert key.start() is True
    assert bridge.dispatch is not None
    bridge.dispatch("flags", key.keycode, key.mask, False)
    press = key.current_press
    assert key.held and press is not None and not press.cancelled

    key.stop()

    assert not key.held and not key.ok and not key.lost
    assert press.cancelled and calls == ["down", "up"]
    assert bridge.stop_calls == 1 and bridge.exited.wait(WAIT)
    bridge.dispatch("flags", key.keycode, key.mask, False)
    key.handle("flags", key.keycode, key.mask)
    key.stop()
    assert not key.held and not key.lost and calls == ["down", "up"]
    assert key.current_press is press and press.cancelled


def test_stop_wins_over_a_racing_finish_and_a_late_loss_callback() -> None:
    calls: list[str] = []
    bridge = BlockingBridge(stop_ends_loop=False)
    key = HoldKey("right_option", on_down=lambda: calls.append("down"),
                  on_up=lambda: calls.append("up"), bridge=bridge)
    assert key.start() is True
    assert bridge.dispatch is not None
    bridge.dispatch("flags", key.keycode, key.mask, False)
    press = key.current_press
    attempt, ready = key._attempt, key._ready

    key.stop()
    key._finish(attempt, ready)
    assert not key.lost
    assert bridge.on_lost is not None
    bridge.on_lost()
    key._finish(attempt, ready)

    assert not key.lost and not key.ok and not key.held
    assert press is not None and press.cancelled
    assert calls == ["down", "up"]
    bridge.release.set()
    assert bridge.exited.wait(WAIT)
    assert not key.lost


def test_stop_before_the_run_loop_enters_never_blocks_the_bridge() -> None:
    platform = StopBeforeRunPlatform()

    def on_ready(stop_loop: Callable[[], None]) -> bool:
        stop_loop()
        return True

    hold.listen(platform, lambda kind, keycode, flags, ours: None,
                lambda: None, on_ready, lambda: False)

    assert platform.run_calls == 0


def test_stopping_a_running_bridge_ends_its_run_loop_without_loss() -> None:
    platform = BlockingRunLoopPlatform()
    key = HoldKey("right_option", bridge=platform)
    assert key.start() is True
    assert platform.run_started.wait(WAIT)

    key.stop()

    assert platform.run_stopped.is_set() and platform.run_calls == 1
    assert not key.ok and not key.lost and not key.held
