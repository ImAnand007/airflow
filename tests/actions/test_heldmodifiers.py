from __future__ import annotations

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest

from runtime import keys
from runtime.background import PidBridge
from runtime.host import events
from runtime.scroll import _QuartzEvents

COMMAND = 1 << 20


@dataclass
class Event:
    flags: int
    fields: dict[int, int] = field(default_factory=dict)
    point: tuple[float, float] = (0.0, 0.0)


class SessionKeyboard:
    """A session that, as the system does, gives a new event the modifiers of the last one posted."""

    kCGEventSourceUserData = 45
    kCGKeyboardEventKeycode = 9
    kCGSessionEventTap = 1
    kCGEventLeftMouseDown, kCGEventLeftMouseUp, kCGEventMouseMoved, kCGEventLeftMouseDragged = 1, 2, 5, 6
    kCGEventRightMouseDown, kCGEventRightMouseUp = 3, 4
    kCGMouseButtonLeft, kCGMouseButtonRight = 0, 1
    kCGMouseEventClickState = 13
    kCGEventFlagMaskCommand = COMMAND
    kCGScrollEventUnitPixel = 0

    def __init__(self) -> None:
        self.held = 0
        self.posted: list[Event] = []

    def CGEventCreateKeyboardEvent(self, source: None, code: int, down: bool) -> Event:
        return Event(self.held)

    def CGEventCreateMouseEvent(self, source: None, kind: int, point: tuple[float, float], button: int) -> Event:
        return Event(self.held, point=point)

    def CGEventCreateScrollWheelEvent(self, source: None, unit: int, wheels: int, pixels: float) -> Event:
        return Event(self.held)

    def CGEventCreate(self, source: None) -> Event:
        return Event(self.held)

    def CGEventSetFlags(self, event: Event, flags: int) -> None:
        event.flags = flags

    def CGEventSetIntegerValueField(self, event: Event, name: int, value: int) -> None:
        event.fields[name] = value

    def CGEventGetIntegerValueField(self, event: Event, name: int) -> int:
        return event.fields.get(name, 0)

    def CGEventPost(self, tap: int, event: Event) -> None:
        self.held = event.flags
        self.posted.append(event)

    def CGEventPostToPid(self, pid: int, event: Event) -> None:
        self.CGEventPost(0, event)


@pytest.fixture
def session(keyboard_guard: object) -> Iterator[SessionKeyboard]:
    keyboard = SessionKeyboard()
    events.use_keyboard(keyboard, lambda seconds: None)
    try:
        yield keyboard
    finally:
        events.use_keyboard(keyboard_guard)


@pytest.mark.parametrize("act", [
    lambda: keys.click(10.0, 20.0, settle_s=0),
    lambda: keys.drag(10.0, 20.0, 30.0, 40.0, ms=0, steps=2),
    lambda: keys.move_pointer(10.0, 20.0),
    lambda: PidBridge().click(10.0, 20.0, 41),
])
def test_the_pointer_after_a_key_combo_does_not_hold_the_modifier_of_the_combo(session, act) -> None:
    keys.press("cmd+b")
    sent_before = len(session.posted)
    assert session.held == COMMAND

    act()

    pointer_events = session.posted[sent_before:]
    assert pointer_events and all(event.flags == 0 for event in pointer_events)


@pytest.mark.parametrize("turn", [
    lambda: _QuartzEvents().wheel(-100.0),
    lambda: PidBridge().wheel(-100.0, 41),
])
def test_the_wheel_after_a_key_combo_does_not_hold_the_modifier_of_the_combo(session, monkeypatch, turn) -> None:
    monkeypatch.setitem(sys.modules, "Quartz", session)
    keys.press("cmd+b")

    turn()

    assert session.posted[-1].flags == 0
