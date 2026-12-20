"""Test takeover and event tagging with fake Quartz events."""
import types
from types import SimpleNamespace

import pytest

from runtime import keys
from runtime.host import events
from runtime.safety import StopFlag
from runtime.takeover import MOVE_THRESHOLD_PX, TakeoverWatcher, classify


class FakeEvent:
    def __init__(self, point=(0.0, 0.0), **data):
        self.data = data
        self.fields = {}
        self.point = point


class FakeQuartz(types.ModuleType):
    """The slice of Quartz keys.py and takeover.py use, recording what gets posted."""

    def __init__(self):
        super().__init__("Quartz")
        self.posted = []
        self.kCGEventSourceUserData, self.kCGHIDEventTap = 45, 0
        self.kCGEventFlagMaskCommand, self.kCGEventFlagMaskShift = 1 << 20, 1 << 17
        self.kCGEventFlagMaskAlternate, self.kCGEventFlagMaskControl = 1 << 19, 1 << 18
        self.kCGEventLeftMouseDown, self.kCGEventLeftMouseUp = 1, 2
        self.kCGEventMouseMoved, self.kCGEventLeftMouseDragged = 5, 6
        self.kCGEventRightMouseDragged, self.kCGEventOtherMouseDragged = 7, 8
        self.kCGMouseButtonLeft, self.kCGSessionEventTap = 0, 1
        self.kCGHeadInsertEventTap, self.kCGEventTapOptionListenOnly = 0, 1
        self.kCGEventKeyDown, self.kCGEventRightMouseDown = 10, 11
        self.kCGEventOtherMouseDown, self.kCGEventScrollWheel = 12, 22

    def CGEventMaskBit(self, const):
        return 1 << const

    def CGEventTapCreate(self, *a):
        return None

    def CGEventCreateKeyboardEvent(self, src, code, down):
        return FakeEvent(code=code, down=down)

    def CGEventCreateMouseEvent(self, src, kind, pos, button):
        return FakeEvent(point=(float(pos[0]), float(pos[1])), kind=kind, button=button)

    def CGEventCreate(self, src):
        return FakeEvent(point=(0.0, 0.0))

    def CGEventGetLocation(self, ev):
        return SimpleNamespace(x=ev.point[0], y=ev.point[1])

    def CGEventKeyboardSetUnicodeString(self, ev, length, text):
        ev.data["text"] = text

    def CGEventSetFlags(self, ev, flags):
        ev.data["flags"] = flags

    def CGEventSetIntegerValueField(self, ev, field, value):
        ev.fields[field] = value

    def CGEventGetIntegerValueField(self, ev, field):
        return ev.fields.get(field, 0)

    def CGEventPost(self, tap, ev):
        self.posted.append(ev)


@pytest.fixture
def quartz(keyboard_guard):
    fake = FakeQuartz()
    events.use_keyboard(fake)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def test_classify_every_kind():
    assert classify("key", True, 0.0) == "ours"
    assert classify("mouse", True, 500.0) == "ours"
    assert classify("move", True, 500.0) == "ours"
    assert classify("scroll", True, 0.0) == "ours"
    assert classify("key", False, 0.0) == "user"
    assert classify("mouse", False, 0.0) == "user"
    assert classify("scroll", False, 0.0) == "user"
    assert classify("move", False, 0.0) == "ignore"
    assert classify("move", False, MOVE_THRESHOLD_PX) == "ignore"       # at the threshold: rest
    assert classify("move", False, MOVE_THRESHOLD_PX + 1) == "user"
    assert classify("move", False, 100.0, threshold_px=200.0) == "ignore"
    assert classify("nonsense", False, 500.0) == "ignore"


def test_every_posted_event_is_tagged_and_read_back(quartz):
    keys.press("cmd+l")
    keys.type_text("hola")
    keys.click(10, 20)
    keys.glide_to(60, 60)
    assert quartz.posted
    assert all(ev.fields[quartz.kCGEventSourceUserData] == keys.MAGIC for ev in quartz.posted)
    assert all(keys.is_ours(ev) for ev in quartz.posted)
    assert keys.is_ours(FakeEvent()) is False


def test_release_modifiers_lets_go_of_all_four_and_the_mouse(quartz):
    events.own_codes(set(), set(), mouse=True)
    try:
        keys.release_modifiers()
        assert not events.owns_any()
    finally:
        events.release_own(set(), set(), mouse=True)

    assert len(quartz.posted) == 5
    ups = [ev for ev in quartz.posted if ev.data.get("down") is False]
    assert [ev.data["code"] for ev in ups] == list(keys.MODIFIER_KEYCODES)
    assert quartz.posted[-1].data["kind"] == quartz.kCGEventLeftMouseUp
    assert all(keys.is_ours(ev) for ev in quartz.posted)


def test_start_returns_false_when_the_tap_cannot_be_created() -> None:
    class UnavailableTap(TakeoverWatcher):
        def _run(self, platform: object | None = None) -> None:
            super()._run(FakeQuartz())

    watcher = UnavailableTap(StopFlag())
    assert watcher.start(timeout=1.0) is False
    assert not watcher.is_healthy and watcher.stop.is_set()


def test_watcher_ignores_input_while_disarmed(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    w._on_event("key", FakeEvent())
    assert not stop.is_set() and seen == [] and quartz.posted == []


def test_watcher_reacts_once_per_arming(quartz: FakeQuartz) -> None:
    """Release each held input once and react again after rearming."""
    stop = StopFlag()
    seen: list[str] = []
    watcher = TakeoverWatcher(stop, on_takeover=seen.append)
    key = keys.KEYCODES["c"]
    modifier = keys.MODIFIER_KEYCODES[0]

    with watcher.acting():
        events.own_codes({key}, {modifier}, mouse=True)
        watcher._on_event("key", FakeEvent())

        assert stop.is_set() and seen == ["key"]
        assert not events.owns_any()
        key_up, modifier_up, mouse_up = quartz.posted
        assert key_up.data["code"] == key and key_up.data["down"] is False
        assert modifier_up.data["code"] == modifier and modifier_up.data["down"] is False
        assert mouse_up.data["kind"] == quartz.kCGEventLeftMouseUp

        stop.clear()
        watcher._on_event("key", FakeEvent())
        assert not stop.is_set() and seen == ["key"]
        assert quartz.posted == [key_up, modifier_up, mouse_up]

    with watcher.acting():
        watcher._on_event("mouse", FakeEvent())

    assert seen == ["key", "mouse"] and stop.is_set()
    assert quartz.posted == [key_up, modifier_up, mouse_up]


def test_watcher_stops_without_releasing_user_input(quartz: FakeQuartz) -> None:
    """Manual input must not trigger synthetic releases when the agent holds nothing."""
    stop = StopFlag()
    watcher = TakeoverWatcher(stop)

    with watcher.acting():
        watcher._on_event("mouse", FakeEvent())

    assert stop.is_set()
    assert quartz.posted == []


def test_watcher_never_stops_on_its_own_events(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    ours = FakeEvent()
    ours.fields[quartz.kCGEventSourceUserData] = keys.MAGIC
    with w.acting():
        w._on_event("key", ours)
        w._on_event("mouse", ours)
    assert not stop.is_set() and seen == [] and quartz.posted == []


def test_watcher_ignores_a_resting_hand_but_stops_a_swipe(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    with w.acting():
        w._on_event("move", FakeEvent(point=(0.0, 0.0)))    # first move after arming: baseline
        w._on_event("move", FakeEvent(point=(8.0, 0.0)))    # 8 px: a hand resting
        assert not stop.is_set()
        w._on_event("move", FakeEvent(point=(300.0, 0.0)))  # a real swipe
    assert seen == ["move"] and stop.is_set()


class FakeClock:
    """A clock the test moves by hand, so no test ever waits for a real window."""

    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


def moves(w, clock, points, dt=0.05):
    """Feed one move per point, each dt later than the last."""
    for p in points:
        clock.advance(dt)
        w._on_event("move", FakeEvent(point=p))


def test_a_slow_drag_adds_up_and_counts_as_a_takeover(quartz):
    """Ten points per event is under any per-event threshold, but it is still the user."""
    stop, seen, clock = StopFlag(), [], FakeClock()
    w = TakeoverWatcher(stop, on_takeover=seen.append, clock=clock)
    with w.acting():
        w._on_event("move", FakeEvent(point=(0.0, 0.0)))          # baseline
        moves(w, clock, [(10.0 * i, 0.0) for i in range(1, 5)])   # 40 px in the window: still rest
        assert not stop.is_set()
        moves(w, clock, [(50.0, 0.0)])                            # 50 px in the window: the user
    assert seen == ["move"] and stop.is_set()


def test_a_hand_that_keeps_jittering_in_place_is_never_a_takeover(quartz):
    """The same little movements, spread out past the window, never add up."""
    stop, seen, clock = StopFlag(), [], FakeClock()
    w = TakeoverWatcher(stop, on_takeover=seen.append, clock=clock)
    with w.acting():
        w._on_event("move", FakeEvent(point=(0.0, 0.0)))          # baseline
        moves(w, clock, [(10.0, 0.0), (0.0, 0.0), (10.0, 0.0), (0.0, 0.0),
                         (10.0, 0.0), (0.0, 0.0)], dt=0.2)        # a slow jitter, in place
    assert not stop.is_set() and seen == []


def test_the_window_forgets_old_movement(quartz):
    """Movement older than the window is dropped, so the sum is a live measure."""
    stop, seen, clock = StopFlag(), [], FakeClock()
    w = TakeoverWatcher(stop, on_takeover=seen.append, clock=clock)
    with w.acting():
        w._on_event("move", FakeEvent(point=(0.0, 0.0)))          # baseline
        moves(w, clock, [(30.0, 0.0), (60.0, 0.0)], dt=0.05)      # 60 px: the user is moving
    assert seen == ["move"] and stop.is_set()
    stop, seen, clock = StopFlag(), [], FakeClock()
    w = TakeoverWatcher(stop, on_takeover=seen.append, clock=clock)
    with w.acting():
        w._on_event("move", FakeEvent(point=(0.0, 0.0)))
        moves(w, clock, [(30.0, 0.0), (60.0, 0.0)], dt=1.0)
    assert not stop.is_set() and seen == []


def test_a_click_on_our_own_dialog_does_not_count_as_a_takeover(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    with w.acting(), w.paused():
        w._on_event("mouse", FakeEvent())                     # the user's click on the dialog
        w._on_event("key", FakeEvent())
    assert not stop.is_set() and seen == [] and quartz.posted == []


def test_pausing_nests_with_acting_in_either_order(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    with w.paused():                                          # paused first, armed inside it
        with w.acting():
            w._on_event("mouse", FakeEvent())
    assert not stop.is_set() and seen == []


def test_input_counts_again_once_the_dialog_is_gone(quartz):
    stop, seen = StopFlag(), []
    w = TakeoverWatcher(stop, on_takeover=seen.append)
    with w.acting():
        with w.paused():
            w._on_event("mouse", FakeEvent())
        assert not stop.is_set()
        w._on_event("mouse", FakeEvent())                     # the watcher was never disarmed
    assert seen == ["mouse"] and stop.is_set()


def test_arming_is_counted_so_an_action_inside_a_command_does_not_disarm_it():
    w = TakeoverWatcher(StopFlag())
    w.arm()                                      # the command
    with w.acting():                             # one action inside it
        assert w._armed
    assert w._armed                              # still the user's to interrupt while the next step is decided
    w.disarm()
    assert not w._armed
