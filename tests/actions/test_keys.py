"""Tests for runtime.keys: the stop that has to win over the rest of the movement.

A fake bridge passed through events.use_keyboard records every posted event, so nothing here
touches the real keyboard or pointer.
"""
from types import SimpleNamespace

import pytest

from runtime import keys
from runtime.host import events


class FakeEvent:
    def __init__(self, point=(0.0, 0.0), **data):
        self.data = data
        self.fields = {}
        self.point = point


class FakeQuartz:
    """The slice of the events bridge keys.py uses, recording what gets posted."""

    def __init__(self):
        self.posted = []
        self.pointer = (0.0, 0.0)
        self.idle_in_seconds = 0.0
        self.idle_query = None
        self.kCGEventSourceUserData = 45
        self.kCGHIDEventTap = 0
        self.kCGEventLeftMouseUp = 2
        self.kCGEventLeftMouseDown = 1
        self.kCGEventLeftMouseDragged = 6
        self.kCGEventMouseMoved = 5
        self.kCGEventRightMouseDown = 11
        self.kCGEventRightMouseUp = 12
        self.kCGMouseButtonLeft = 0
        self.kCGMouseButtonRight = 1
        self.kCGMouseEventClickState = 13
        self.kCGEventSourceStateHIDSystemState = 14

    def CGEventCreateKeyboardEvent(self, src, code, down):
        return FakeEvent(code=code, down=down)

    def CGEventCreateMouseEvent(self, src, kind, pos, button):
        return FakeEvent(point=(float(pos[0]), float(pos[1])), kind=kind, button=button)

    def CGEventCreate(self, src):
        return FakeEvent(point=self.pointer)

    def CGEventGetLocation(self, ev):
        return SimpleNamespace(x=ev.point[0], y=ev.point[1])

    def CGEventSourceSecondsSinceLastEventType(self, state, kind):
        self.idle_query = (state, kind)
        return self.idle_in_seconds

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


class StopAfter:
    """A stop flag that turns True on the (n+1)-th question, and counts the questions."""

    def __init__(self, n):
        self.n, self.asked = n, 0

    def __call__(self):
        self.asked += 1
        return self.asked > self.n


@pytest.fixture
def quartz(keyboard_guard):
    fake = FakeQuartz()
    events.use_keyboard(fake)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def typed(quartz):
    """The text of each key-down posted so far: one entry per typed chunk."""
    return [ev.data["text"] for ev in quartz.posted if ev.data.get("down") is True]


def test_typing_stops_before_the_next_chunk(quartz):
    stop = StopAfter(1)
    assert keys.type_text("x" * 64, chunk=16, delay=0.0, should_stop=stop) is False
    assert typed(quartz) == ["x" * 16]                 # the chunks after the stop never went out
    assert stop.asked == 2                             # asked once before each chunk it typed


def test_typing_stops_with_nothing_typed_when_the_stop_came_first(quartz):
    assert keys.type_text("hola", should_stop=lambda: True) is False
    assert quartz.posted == []


def test_typing_that_finishes_says_so(quartz):
    assert keys.type_text("hola", should_stop=lambda: False) is True
    assert typed(quartz) == ["hola"]


def test_typing_without_a_stop_is_unchanged(quartz):
    assert keys.type_text("hola") is True
    assert typed(quartz) == ["hola"]
    assert [ev.data["down"] for ev in quartz.posted] == [True, False]
    assert all(keys.is_ours(ev) for ev in quartz.posted)


def test_the_glide_stops_where_it_is(quartz):
    stop = StopAfter(3)
    assert keys.glide_to(200.0, 0.0, ms=0, steps=20, should_stop=stop) is False
    assert len(quartz.posted) == 3
    assert stop.asked == 4                             # asked before each step, and once more
    assert all(ev.data["kind"] == quartz.kCGEventMouseMoved for ev in quartz.posted)


def test_a_glide_that_finishes_says_so(quartz):
    assert keys.glide_to(200.0, 0.0, ms=0, steps=5, should_stop=lambda: False) is True
    assert len(quartz.posted) == 5


def test_a_glide_that_is_already_there_moves_nothing_and_stops_nothing(quartz):
    assert keys.glide_to(1.0, 0.0, should_stop=lambda: True) is True
    assert quartz.posted == []


def test_pointer_position_reads_through_the_bridge(quartz):
    quartz.pointer = (12.0, 34.0)
    assert keys.pointer_position() == (12.0, 34.0)


def test_pointer_idle_seconds_reads_through_the_bridge(quartz):
    quartz.idle_in_seconds = 7.5
    assert keys.pointer_idle_seconds() == 7.5
    assert quartz.idle_query == (quartz.kCGEventSourceStateHIDSystemState, quartz.kCGEventMouseMoved)


def test_move_pointer_posts_one_tagged_move_through_the_bridge(quartz):
    keys.move_pointer(8.0, 9.0)
    assert len(quartz.posted) == 1
    event = quartz.posted[0]
    assert event.data["kind"] == quartz.kCGEventMouseMoved
    assert event.point == (8.0, 9.0)
    assert keys.is_ours(event)


@pytest.fixture
def no_sleep(monkeypatch):
    """The holds of a drag are real seconds; the test does not wait for them."""
    monkeypatch.setattr(keys.time, "sleep", lambda s: None)


def test_a_double_right_click_posts_two_tagged_pairs_with_click_counts(quartz, no_sleep):
    assert keys.click(4.0, 5.0, count=2, button="right", settle_s=0.0) is True
    down_up = [quartz.kCGEventRightMouseDown, quartz.kCGEventRightMouseUp]
    assert [ev.data["kind"] for ev in quartz.posted] == down_up * 2
    assert [ev.fields[quartz.kCGMouseEventClickState] for ev in quartz.posted] == [1, 1, 2, 2]
    assert all(ev.data["button"] == quartz.kCGMouseButtonRight for ev in quartz.posted)
    assert all(keys.is_ours(ev) for ev in quartz.posted)


def test_drag_presses_steps_and_releases_all_tagged_in_order(quartz, no_sleep):
    assert keys.drag(0.0, 0.0, 100.0, 50.0, steps=4) is True
    kinds = [ev.data["kind"] for ev in quartz.posted]
    assert kinds == [quartz.kCGEventLeftMouseDown] + [quartz.kCGEventLeftMouseDragged] * 4 \
        + [quartz.kCGEventLeftMouseUp]
    assert all(keys.is_ours(ev) for ev in quartz.posted)
    assert quartz.posted[0].point == (0.0, 0.0)               # the press is on the source
    assert quartz.posted[-1].point == (100.0, 50.0)           # the release is exactly on the destination


def test_the_drag_steps_end_on_the_destination(quartz, no_sleep):
    assert keys.drag(0.0, 0.0, 200.0, 0.0, steps=5) is True
    moved = [ev.point for ev in quartz.posted if ev.data["kind"] == quartz.kCGEventLeftMouseDragged]
    assert moved[-1] == (200.0, 0.0)
    assert moved == sorted(moved)                             # it moves forward, never back


def test_a_stop_in_the_middle_releases_the_button(quartz, no_sleep):
    stop = StopAfter(3)
    assert keys.drag(0.0, 0.0, 100.0, 0.0, steps=10, should_stop=stop) is False
    kinds = [ev.data["kind"] for ev in quartz.posted]
    assert kinds[-1] == quartz.kCGEventLeftMouseUp            # the button is never left down
    assert kinds.count(quartz.kCGEventLeftMouseDragged) == 2
    assert quartz.posted[-1].point == quartz.posted[-2].point  # released where the pointer is
    assert stop.asked == 4                                    # asked before the press and each step


def test_a_drag_stopped_before_it_starts_posts_nothing(quartz, no_sleep):
    assert keys.drag(0.0, 0.0, 100.0, 0.0, should_stop=lambda: True) is False
    assert quartz.posted == []



def test_events_enter_at_the_session_unless_the_settings_say_the_hardware_level(monkeypatch):
    import types

    import runtime.fast as F
    Q = types.SimpleNamespace(kCGHIDEventTap=0, kCGSessionEventTap=1)
    real = F.config
    assert keys._tap(Q) == 1                               # what data/fast.yaml ships
    monkeypatch.setattr(F, "config", lambda: {**real(), "input": {"tap": "hid"}})
    assert keys._tap(Q) == 0
    monkeypatch.setattr(F, "config", lambda: {k: v for k, v in real().items() if k != "input"})
    assert keys._tap(Q) == 1


@pytest.fixture
def phone_mirror(monkeypatch):
    """The app in front is one that takes only what looks like real hardware."""
    import runtime.fast as F
    real = F.config
    monkeypatch.setattr(F, "config", lambda: {**real(), "input": {"tap": "session", "hardware_apps": ["com.example.mirror"]}})
    keys.acting_on("com.example.mirror")
    yield
    keys.acting_on(None)


def strokes(quartz):
    """(key code, down) of every key event posted, in order."""
    return [(ev.data["code"], ev.data["down"]) for ev in quartz.posted if "code" in ev.data]


def test_for_such_an_app_events_enter_at_the_hardware_level_and_never_go_to_its_process(quartz, phone_mirror):
    import types
    assert keys._tap(types.SimpleNamespace(kCGHIDEventTap=0, kCGSessionEventTap=1)) == 0
    sent_to_a_process = []
    quartz.CGEventPostToPid = lambda pid, ev: sent_to_a_process.append(pid)

    keys.press("escape", pid=41)

    assert sent_to_a_process == [] and strokes(quartz) == [(53, True), (53, False)]


def test_for_such_an_app_text_is_typed_as_keys_with_shift_and_accents_as_keys_of_their_own(quartz, phone_mirror):
    assert keys.type_text("Hi!", should_stop=lambda: False) is True

    shift = 56
    assert strokes(quartz) == [(shift, True), (4, True), (4, False), (shift, False),        # H
                               (34, True), (34, False),                                       # i
                               (shift, True), (18, True), (18, False), (shift, False)]       # !
    assert all("text" not in ev.data for ev in quartz.posted)                               # no characters carried

    quartz.posted.clear()
    keys.type_text("ñ", should_stop=lambda: False)
    option = 58
    assert strokes(quartz) == [(option, True), (45, True), (45, False), (option, False), (45, True), (45, False)]


def test_for_such_an_app_a_modifier_is_pressed_as_a_key(quartz, phone_mirror):
    keys.press("cmd+1")

    assert strokes(quartz) == [(55, True), (18, True), (18, False), (55, False)]


def test_other_apps_are_typed_to_as_before(quartz):
    keys.acting_on("com.apple.TextEdit")
    keys.type_text("hola", should_stop=lambda: False)

    assert [ev.data.get("text") for ev in quartz.posted if ev.data.get("down") is True] == ["hola"]
    keys.acting_on(None)


def test_click_stopped_before_it_starts_posts_nothing(quartz):
    stop = StopAfter(0)
    assert keys.click(4.0, 5.0, should_stop=stop) is False
    assert quartz.posted == []
    assert stop.asked == 1


def test_click_stopped_after_the_button_down_still_releases_it(quartz):
    stop = StopAfter(1)
    assert keys.click(4.0, 5.0, settle_s=0.0, should_stop=stop) is False
    assert [ev.data["kind"] for ev in quartz.posted] == [quartz.kCGEventLeftMouseDown, quartz.kCGEventLeftMouseUp]
    assert not events.owns_any()
    assert stop.asked == 2


def test_double_click_stopped_between_counts_posts_one_pair(quartz):
    stop = StopAfter(2)
    assert keys.click(4.0, 5.0, count=2, settle_s=0.0, should_stop=stop) is False
    assert [ev.data["kind"] for ev in quartz.posted] == [quartz.kCGEventLeftMouseDown, quartz.kCGEventLeftMouseUp]
    assert [ev.fields[quartz.kCGMouseEventClickState] for ev in quartz.posted] == [1, 1]
    assert not events.owns_any()
    assert stop.asked == 3


def test_a_table_waits_around_the_keys_that_change_cell_and_other_texts_do_not(monkeypatch):
    waits = []
    monkeypatch.setattr(events, "send_key", lambda *_: None)
    monkeypatch.setattr(events, "pause", waits.append)

    keys.type_text("a\tb\nc", chunk=1, delay=0.0)
    in_a_table = [wait for wait in waits if wait > 0]
    waits.clear()
    keys.type_text("a\nb\nc", chunk=1, delay=0.0)

    assert in_a_table == [0.05] * 4 and not any(waits)
