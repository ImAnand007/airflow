import pytest

from runtime.background import PidBridge
from runtime.background.scroll import wheel_in_steps
from runtime.host import events
from runtime.scroll import WHEEL_STEP_PX
from tests.support.keyfakes import Keyboard, LiveReader


class FakeEvent:
    def __init__(self, kind, action=None, text=None):
        self.kind = kind
        self.action = action
        self.text = text
        self.fields = {}


class FakeBridge:
    kCGEventSourceUserData = 45
    kCGEventLeftMouseDown = 1
    kCGEventLeftMouseUp = 2
    kCGEventRightMouseDown = 11
    kCGEventRightMouseUp = 12
    kCGEventMouseMoved = 5
    kCGEventLeftMouseDragged = 6
    kCGMouseButtonLeft = 0
    kCGMouseButtonRight = 1
    kCGMouseEventClickState = 13
    kCGEventFlagMaskCommand = 1
    kCGEventFlagMaskShift = 2
    kCGEventFlagMaskAlternate = 4
    kCGEventFlagMaskControl = 8

    def __init__(self):
        self.posted = []

    def CGEventCreateKeyboardEvent(self, source, code, down):
        return FakeEvent("key", action=down)

    def CGEventCreateMouseEvent(self, source, kind, point, button):
        event = FakeEvent("mouse", action=kind)
        event.point = point
        event.button = button
        return event

    def CGEventKeyboardSetUnicodeString(self, event, length, text):
        event.text = text

    def CGEventSetFlags(self, event, flags):
        event.fields["flags"] = flags

    def CGEventSetIntegerValueField(self, event, field, value):
        event.fields[field] = value

    def CGEventGetIntegerValueField(self, event, field):
        return event.fields.get(field, 0)

    def CGEventPost(self, tap, event):
        self.posted.append((None, event))

    def CGEventPostToPid(self, pid, event):
        self.posted.append((pid, event))


class StopAfter:
    def __init__(self, allowed):
        self.allowed, self.asked = allowed, 0

    def __call__(self):
        self.asked += 1
        return self.asked > self.allowed


@pytest.fixture
def quartz(keyboard_guard):
    fake = FakeBridge()
    events.use_keyboard(fake, lambda seconds: None)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def test_a_stopped_bridge_does_not_press_a_key(quartz):
    bridge = PidBridge(should_stop=lambda: True)

    assert bridge.press("cmd+s", 41) is False
    assert quartz.posted == []


def test_a_stopped_bridge_does_not_type_text(quartz):
    bridge = PidBridge(should_stop=lambda: True)

    assert bridge.type_text("hola", 41) is False
    assert quartz.posted == []


def test_a_stopped_bridge_does_not_click(quartz):
    bridge = PidBridge(should_stop=lambda: True)

    assert bridge.click(10.0, 20.0, 41) is False
    assert quartz.posted == []


def test_a_stopped_bridge_does_not_turn_the_wheel(quartz):
    bridge = PidBridge(should_stop=lambda: True)

    assert bridge.wheel(100.0, 41) is False
    assert quartz.posted == []


def test_a_bridge_stop_while_pressing_releases_the_key(quartz):
    bridge = PidBridge(should_stop=StopAfter(1))

    assert bridge.press("cmd+s", 41) is False
    assert [(pid, event.action) for pid, event in quartz.posted] == [(41, True), (41, False)]


def test_a_bridge_stop_while_typing_sends_no_more_chunks(quartz):
    bridge = PidBridge(should_stop=StopAfter(1))

    assert bridge.type_text("x" * 32, 41) is False
    assert [event.text for _, event in quartz.posted if event.action is True] == ["x" * 16]


@pytest.mark.parametrize(("role", "presses"), [("AXTextField", 1), ("AXGroup", 5)])
def test_a_window_behind_that_reads_keys_one_by_one_is_not_given_them_in_one_piece(quartz, role, presses):
    reader = LiveReader()
    reader.ax.focus = "focused"
    reader.ax.says("focused", AXRole=role)

    assert PidBridge.for_executor(Keyboard(reader)).type_text("12+3=", 41)

    assert len([event for _, event in quartz.posted if event.action is True]) == presses


def test_a_bridge_stop_after_the_click_down_releases_the_button(quartz):
    bridge = PidBridge(should_stop=StopAfter(1))

    assert bridge.click(10.0, 20.0, 41) is False
    assert [event.action for _, event in quartz.posted] == [
        quartz.kCGEventLeftMouseDown,
        quartz.kCGEventLeftMouseUp,
    ]


def test_wheel_in_steps_stops_before_the_next_step():
    steps = []

    assert wheel_in_steps(steps.append, 1000.0, StopAfter(1)) is False
    assert steps == [WHEEL_STEP_PX]
