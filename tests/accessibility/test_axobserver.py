from __future__ import annotations

import threading

from runtime.host import axobserver


class FakeApplicationServices:
    def __init__(self, create_result=(0, "observer"), add_result: int = 0) -> None:
        self.create_result = create_result
        self.add_result = add_result
        self.callback = None

    def AXUIElementCreateApplication(self, pid: int) -> str:
        return f"app-{pid}"

    def AXObserverCreate(self, pid: int, callback, out) -> tuple:
        self.callback = callback
        return self.create_result

    def AXObserverAddNotification(self, observer, application, name, refcon) -> int:
        return self.add_result

    def AXObserverGetRunLoopSource(self, observer) -> str:
        return "source"


class FakeCoreFoundation:
    kCFRunLoopDefaultMode = "mode"

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails
        self.stopped = threading.Event()

    def CFRunLoopGetCurrent(self) -> str:
        return "loop"

    def CFRunLoopAddSource(self, loop, source, mode) -> None:
        return None

    def CFRunLoopRunInMode(self, mode, seconds, flag) -> None:
        if self.fails:
            raise RuntimeError("run loop failed")
        self.stopped.wait(0.001)

    def CFRunLoopRemoveSource(self, loop, source, mode) -> None:
        return None


def test_the_host_wraps_the_callback_the_way_pyobjc_accepts() -> None:
    wrapped = []
    AS = type("AS", (), {"AXObserverCreate": object()})()
    fn = lambda *arguments: None

    def wrap(target, callback):
        wrapped.append((target, callback))
        return ("closure", callback)

    assert axobserver._closure(AS, fn, wrap) == ("closure", fn)
    assert wrapped == [(AS.AXObserverCreate, fn)]


def test_native_observer_delivers_notifications_and_stops_cleanly() -> None:
    AS = FakeApplicationServices()
    CF = FakeCoreFoundation()
    received, lost = [], []
    stream = axobserver.MacObserver(
        9, ("AXLayoutComplete",), lambda element, name: received.append((element, name)),
        lambda: lost.append(1), modules=lambda: (AS, CF), wrap_callback=lambda target, callback: callback,
    )

    assert stream.start() is True
    AS.callback(None, "element", "AXLayoutComplete", None)
    stream.stop()

    assert received == [("element", "AXLayoutComplete")]
    assert lost == []


def test_a_failed_native_run_loop_reports_observer_loss() -> None:
    AS = FakeApplicationServices()
    CF = FakeCoreFoundation(fails=True)
    lost = threading.Event()
    stream = axobserver.MacObserver(
        9, ("AXLayoutComplete",), lambda element, name: None, lost.set,
        modules=lambda: (AS, CF), wrap_callback=lambda target, callback: callback,
    )

    assert stream.start() is True
    assert lost.wait(1.0)
    stream.stop()


def test_native_observer_start_fails_when_the_observer_cannot_be_created() -> None:
    AS = FakeApplicationServices(create_result=(-25211, None))
    stream = axobserver.MacObserver(
        7, ("AXLayoutComplete",), lambda element, name: None, lambda: None,
        modules=lambda: (AS, FakeCoreFoundation()),
        wrap_callback=lambda target, callback: callback,
    )

    assert stream.start() is False


def test_native_observer_start_fails_when_no_notification_can_be_added() -> None:
    AS = FakeApplicationServices(add_result=-25204)
    stream = axobserver.MacObserver(
        7, ("AXLayoutComplete",), lambda element, name: None, lambda: None,
        modules=lambda: (AS, FakeCoreFoundation()),
        wrap_callback=lambda target, callback: callback,
    )

    assert stream.start() is False
