"""The timing of the readiness loops, on a fake clock and fake snapshots.

Nothing here touches the real accessibility API: `Observer` is exercised only through a
monkeypatched module loader and a fake ApplicationServices.
"""
import time

import pytest

from runtime.axtree import Element, Snapshot
from runtime import ready


def snap(bundle="app", window="window", kinds=(("button", "One"),), web=0):
    """A Snapshot whose fingerprint can be varied: bundle, title, labels, web count."""
    elements = [Element(id=i + 1, role="AXButton", kind=kind, label=label, in_web=i < web)
                for i, (kind, label) in enumerate(kinds)]
    return Snapshot(app={"bundle_id": bundle, "pid": 1}, window=window, elements=elements)


class Clock:
    """A monotonic clock whose `sleep` is the only thing that moves it."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        assert seconds >= 0
        self.now += seconds


def scripted(values):
    """A sample() that walks a fixed list and then repeats its last value."""
    order = list(values)

    def sample():
        return order.pop(0) if len(order) > 1 else order[0]

    return sample


def test_fingerprint_changes_only_when_the_screen_does():
    base = snap(kinds=(("button", "A"), ("link", "B")), web=1)
    assert ready.fingerprint(base) == ready.fingerprint(snap(kinds=(("button", "A"), ("link", "B")), web=1))
    assert ready.fingerprint(base) != ready.fingerprint(snap(bundle="other",
                                                             kinds=(("button", "A"), ("link", "B")), web=1))
    assert ready.fingerprint(base) != ready.fingerprint(snap(kinds=(("button", "A"),), web=1))
    assert ready.fingerprint(base) != ready.fingerprint(snap(kinds=(("button", "A"), ("link", "C")), web=1))
    assert ready.fingerprint(base) != ready.fingerprint(snap(kinds=(("button", "A"), ("link", "B")), web=0))


def test_stable_at_once_after_two_equal_reads():
    clock = Clock()
    only = snap()
    res = ready.wait_stable(lambda: only, timeout_s=2.0, clock=clock, sleep=clock.sleep)
    assert res["stable"] is True
    assert res["last"] is only
    assert res["samples"] == 2
    assert res["ms"] == pytest.approx(120.0)


def test_it_becomes_stable_once_two_reads_agree():
    clock = Clock()
    sample = scripted([snap(kinds=(("button", "A"),)),
                       snap(kinds=(("button", "B"),)),
                       snap(kinds=(("button", "B"),))])
    res = ready.wait_stable(sample, timeout_s=2.0, clock=clock, sleep=clock.sleep)
    assert res["stable"] is True
    assert res["samples"] == 3
    assert res["ms"] == pytest.approx(240.0)


def test_never_stable_respects_the_timeout_exactly():
    clock = Clock()
    counter = [0]

    def sample():
        counter[0] += 1
        return snap(kinds=(("button", f"L{counter[0]}"),))

    res = ready.wait_stable(sample, timeout_s=1.0, interval_s=0.12, clock=clock, sleep=clock.sleep)
    assert res["stable"] is False
    assert res["ms"] == pytest.approx(1000.0)          # the last wait is trimmed to the deadline
    assert res["samples"] == 9                           # 0.00 .. 0.96 every 0.12, then stop
    assert res["last"] is not None


def test_accept_blocks_a_stable_screen_that_is_not_ready():
    clock = Clock()
    empty = snap(kinds=(("button", "A"),), web=0)
    full = snap(kinds=(("button", "A"), ("button", "B")), web=2)
    sample = scripted([empty, empty, empty, full, full])
    res = ready.wait_stable(sample, accept=lambda s: sum(e.in_web for e in s.elements) >= 1,
                            timeout_s=2.0, clock=clock, sleep=clock.sleep)
    assert res["stable"] is True
    assert res["last"] is full
    assert res["samples"] == 5


def test_accept_that_never_comes_true_times_out():
    clock = Clock()
    empty = snap(web=0)
    res = ready.wait_stable(lambda: empty, accept=lambda s: sum(e.in_web for e in s.elements) >= 1,
                            timeout_s=0.5, clock=clock, sleep=clock.sleep)
    assert res["stable"] is False
    assert res["ms"] == pytest.approx(500.0)


def test_wait_page_waits_until_the_page_fills_in():
    clock = Clock()
    reads = [snap(web=0), snap(web=0), snap(kinds=(("link", "A"), ("link", "B")), web=2),
             snap(kinds=(("link", "A"), ("link", "B")), web=2)]
    seen = []

    def capture(reader):
        seen.append(reader)
        return reads.pop(0) if reads else snap(kinds=(("link", "A"), ("link", "B")), web=2)

    reader = object()
    res = ready.wait_page(reader, capture, timeout_s=3.0, min_web=1, clock=clock, sleep=clock.sleep)
    assert res["stable"] is True
    assert res["snapshot"] is res["last"]
    assert sum(1 for e in res["snapshot"].elements if e.in_web) >= 1
    assert seen and all(r is reader for r in seen)


def test_wait_page_gives_up_on_a_page_that_never_loads():
    clock = Clock()
    res = ready.wait_page(object(), lambda reader: snap(web=0), timeout_s=1.0, min_web=1,
                          clock=clock, sleep=clock.sleep)
    assert res["stable"] is False
    assert res["snapshot"] is not None
    assert res["ms"] == pytest.approx(1000.0)


def test_wait_change_reports_when_nothing_moved():
    clock = Clock()
    still = snap()
    res = ready.wait_change(object(), lambda reader: still, ready.fingerprint(still),
                            timeout_s=0.5, clock=clock, sleep=clock.sleep)
    assert res["changed"] is False
    assert res["stable"] is False
    assert res["ms"] == pytest.approx(500.0)


def test_wait_change_sees_the_change_and_settles():
    clock = Clock()
    before = snap(kinds=(("button", "A"),))
    after = snap(kinds=(("button", "A"), ("button", "B")))
    reads = scripted([before, after, after])
    res = ready.wait_change(object(), lambda reader: reads(), ready.fingerprint(before),
                            timeout_s=2.0, clock=clock, sleep=clock.sleep)
    assert res["changed"] is True
    assert res["stable"] is True
    assert res["last"] is after


def test_wake_can_cut_a_wait_short(monkeypatch):
    """An Observer notification lets the next read happen before the interval is up."""
    clock = Clock()
    counter = [0]

    def sample():
        counter[0] += 1
        return snap(kinds=(("button", f"L{counter[0]}"),))

    def wake(seconds):
        clock.now += min(seconds, 0.02)        # a notification arrived almost at once

    res = ready.wait_stable(sample, timeout_s=2.0, interval_s=0.12, clock=clock,
                            sleep=clock.sleep, wake=wake)
    assert res["stable"] is False
    assert res["ms"] == pytest.approx(2000.0)
    assert res["samples"] > 20                  # many more than the 17 a plain sleep would allow


def test_observer_start_fails_when_ax_cannot_be_imported(monkeypatch):
    def boom():
        raise ImportError("no pyobjc here")

    monkeypatch.setattr(ready, "_ax_modules", boom)
    observer = ready.Observer(4321)
    assert observer.start() is False
    assert observer.wait(0) is None            # a failed observer is a plain sleep
    observer.stop()                             # and stopping it is harmless


def test_observer_start_fails_when_ax_refuses_to_create(monkeypatch):
    class AS:
        def AXUIElementCreateApplication(self, pid):
            return "app"

        def AXObserverCreate(self, pid, callback, out):
            return -25211, None                 # API disabled

    monkeypatch.setattr(ready, "_ax_modules", lambda: (AS(), object()))
    observer = ready.Observer(7)
    assert observer.start() is False
    assert observer.wait(0) is None


def test_observer_delivers_a_notification_without_the_real_api(monkeypatch):
    captured = {}

    class AS:
        def AXUIElementCreateApplication(self, pid):
            return "app"

        def AXObserverCreate(self, pid, callback, out):
            captured["callback"] = callback
            return 0, "observer"

        def AXObserverAddNotification(self, observer, element, name, refcon):
            return 0

        def AXObserverGetRunLoopSource(self, observer):
            return "source"

    class CF:
        kCFRunLoopDefaultMode = "mode"

        def CFRunLoopGetCurrent(self):
            return "loop"

        def CFRunLoopAddSource(self, loop, source, mode):
            pass

        def CFRunLoopRunInMode(self, mode, seconds, flag):
            time.sleep(0.001)                   # keep the fake run loop off the CPU

        def CFRunLoopRemoveSource(self, loop, source, mode):
            pass

    monkeypatch.setattr(ready, "_ax_modules", lambda: (AS(), CF()))
    observer = ready.Observer(9, names=("AXLayoutComplete",))
    assert observer.start() is True
    try:
        captured["callback"](None, None, "AXLayoutComplete", None)
        assert observer.wait(0.5) == "AXLayoutComplete"
        assert observer.wait(0) is None
    finally:
        observer.stop()


def test_the_observer_hands_the_system_a_closure_it_accepts(monkeypatch):
    """pyobjc refuses a plain function as the callback; the observer never started because of it."""
    import sys
    import types

    from runtime import ready
    wrapped = []

    def callback_for(target):
        def wrap(fn):
            wrapped.append((target, fn))
            return ("closure", fn)
        return wrap

    monkeypatch.setitem(sys.modules, "objc", types.SimpleNamespace(callbackFor=callback_for))
    AS = types.SimpleNamespace(AXObserverCreate=object())
    fn = lambda *a: None                                     # noqa: E731
    assert ready._closure(AS, fn) == ("closure", fn)
    assert wrapped == [(AS.AXObserverCreate, fn)]


def test_without_pyobjc_the_function_is_used_as_it_is(monkeypatch):
    import sys

    from runtime import ready
    monkeypatch.setitem(sys.modules, "objc", None)           # importing it fails
    fn = lambda *a: None                                     # noqa: E731
    assert ready._closure(object(), fn) is fn


def test_the_observer_counts_what_it_hears():
    from runtime import ready
    o = ready.Observer(1)
    assert o.heard == 0
    o._callback(None, None, "AXValueChanged", None)
    o._callback(None, None, "AXCreated", None)
    assert o.heard == 2 and o.last_at > 0
    assert "AXValueChanged" in ready.NOTIFICATIONS and "AXSheetCreated" in ready.NOTIFICATIONS
