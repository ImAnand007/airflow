import threading
import time

from runtime.activation import Activation, HoldKey, Settings

WAIT = 2.0


class FakeBridge:
    def __init__(self, install=True, delay=None, lose_before_ready=False, respect_cancel=True):
        self.install = install
        self.delay = delay
        self.lose_before_ready = lose_before_ready
        self.respect_cancel = respect_cancel
        self.entered = threading.Event()
        self.finish = threading.Event()
        self.running = threading.Event()
        self.exited = threading.Event()
        self.ready_answers = []
        self.stop_calls = 0
        self.dispatch = None
        self.lose = None

    def run(self, on_event, on_lost, on_ready, is_cancelled):
        self.dispatch = on_event
        self.lose = on_lost
        self.entered.set()
        try:
            if self.delay is not None:
                self.delay.wait(WAIT)
            if self.respect_cancel and is_cancelled():
                return
            if not self.install:
                return
            if self.lose_before_ready:
                on_lost()
                return
            should_run = on_ready(self._stop_loop)
            self.ready_answers.append(should_run)
            if not should_run:
                return
            self.running.set()
            self.finish.wait(WAIT)
            self.running.clear()
        finally:
            self.exited.set()

    def _stop_loop(self):
        self.stop_calls += 1
        self.finish.set()


class FakeEvent:
    pass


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

    def __init__(self, enabled=True, on_run=None):
        self.enabled = enabled
        self.on_run = on_run
        self.callback = None
        self.tap = object()
        self.enable_calls = 0
        self.run_calls = 0
        self.stop_calls = 0
        self.field_reads = 0

    def CGEventMaskBit(self, kind):
        return 1 << kind

    def CGEventTapCreate(self, *arguments):
        self.callback = arguments[-2]
        return self.tap

    def CFMachPortCreateRunLoopSource(self, *arguments):
        return object()

    def CFRunLoopGetCurrent(self):
        return self

    def CFRunLoopAddSource(self, *arguments):
        pass

    def CGEventTapEnable(self, tap, enabled):
        self.enable_calls += 1

    def CGEventTapIsEnabled(self, tap):
        return self.enabled

    def CFRunLoopRun(self):
        self.run_calls += 1
        if self.on_run is not None:
            self.on_run()

    def CFRunLoopStop(self, loop):
        self.stop_calls += 1

    def CGEventGetIntegerValueField(self, event, field):
        self.field_reads += 1
        raise AssertionError("event fields were read for a disabled tap")

    def CGEventGetFlags(self, event):
        self.field_reads += 1
        raise AssertionError("event fields were read for a disabled tap")


def wait_until(condition, timeout=WAIT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.001)
    return condition()


def test_a_lost_tap_cancels_the_press_releases_the_microphone_and_rejects_events():
    calls = []
    bridge = FakeBridge()
    key = HoldKey("right_option", on_down=lambda: calls.append("down"),
                  on_up=lambda: calls.append("up"), bridge=bridge)
    activation = Activation(Settings(mode="hold"), key=key)
    activation.on_press(lambda: calls.append("microphone-down"))
    activation.on_release(lambda: calls.append("microphone-up"))

    assert activation.start() is True
    bridge.dispatch("flags", key.keycode, key.mask, False)
    press = key.current_press
    assert key.held and activation.open and press is not None and not press.cancelled

    bridge.lose()

    assert key.lost and activation.lost and not key.ok
    assert not key.held and not activation.open and press.cancelled
    assert calls == ["down", "microphone-down", "up", "microphone-up"]
    assert bridge.stop_calls == 1
    assert bridge.exited.wait(WAIT)

    bridge.dispatch("flags", key.keycode, key.mask, False)
    key.handle("flags", key.keycode, key.mask)
    bridge.lose()

    assert not key.held and calls == ["down", "microphone-down", "up", "microphone-up"]
    assert key.current_press is press and press.cancelled
    assert activation.start() is False


def test_activation_lost_is_false_for_modes_without_a_held_key():
    class LostKey:
        lost = True

    assert Activation(Settings(mode="wake"), key=LostKey()).lost is False
    assert Activation(Settings(mode="always"), key=LostKey()).lost is False


def test_release_callbacks_are_added_after_the_callbacks_the_key_already_had():
    calls = []
    key = HoldKey("right_option", on_up=lambda: calls.append("earlier"))
    activation = Activation(Settings(mode="hold"), key=key)

    activation.on_release(lambda: calls.append("first"))
    activation.on_release(lambda: calls.append("second"))
    key.handle("flags", key.keycode, key.mask)
    key.handle("flags", key.keycode, 0)

    assert calls == ["earlier", "first", "second"]


def test_a_mode_without_a_held_key_adds_no_release_callback():
    key = HoldKey("right_option")
    Activation(Settings(mode="always"), key=key).on_release(lambda: None)

    assert key.on_up is None


def test_both_disabled_events_fail_closed_before_any_event_field_is_read():
    for kind in (FakePlatform.kCGEventTapDisabledByTimeout, FakePlatform.kCGEventTapDisabledByUserInput):
        platform = FakePlatform()
        platform.on_run = lambda: platform.callback(None, kind, FakeEvent(), None)
        key = HoldKey("right_option")

        key._run(platform)

        assert key.lost and not key.ok and not key.held
        assert platform.field_reads == 0 and platform.stop_calls == 1


def test_a_tap_that_is_not_enabled_never_reports_ready_or_runs():
    platform = FakePlatform(enabled=False)
    key = HoldKey("right_option", bridge=platform)

    assert key.start(timeout=1.0) is False
    assert not key.ok and not key.lost and platform.run_calls == 0
    assert platform.enable_calls == 1


def test_an_unexpected_loop_end_fails_closed_permanently():
    bridge = FakeBridge()
    key = HoldKey("right_option", bridge=bridge)
    assert key.start() is True

    bridge.finish.set()

    assert bridge.exited.wait(WAIT)
    assert wait_until(lambda: key.lost)
    assert not key.ok and not key.held
    key.handle("flags", key.keycode, key.mask)
    assert not key.held


def test_a_start_that_times_out_never_becomes_ready_later():
    bridge = FakeBridge(delay=threading.Event(), respect_cancel=False)
    key = HoldKey("right_option", bridge=bridge)

    assert key.start(timeout=0.02) is False
    bridge.delay.set()

    assert bridge.exited.wait(WAIT)
    assert bridge.ready_answers == [False]
    assert not bridge.running.is_set() and not key.ok and not key.lost


def test_a_stop_during_start_releases_the_waiter_and_prevents_a_late_start():
    bridge = FakeBridge(delay=threading.Event())
    key = HoldKey("right_option", bridge=bridge)
    results = []
    starter = threading.Thread(target=lambda: results.append(key.start(timeout=5.0)))
    starter.start()
    assert bridge.entered.wait(WAIT)

    key.stop()
    starter.join(WAIT)
    bridge.delay.set()

    assert results == [False]
    assert bridge.exited.wait(WAIT)
    assert not bridge.running.is_set() and not key.ok and not key.lost


def test_a_tap_lost_during_start_releases_the_waiter():
    bridge = FakeBridge(lose_before_ready=True)
    key = HoldKey("right_option", bridge=bridge)

    assert key.start(timeout=5.0) is False
    assert bridge.exited.wait(WAIT)
    assert key.lost and not key.ok and not key.held
