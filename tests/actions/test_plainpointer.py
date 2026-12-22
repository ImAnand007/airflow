from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import keys
from runtime.host import events
from tests.actions.test_keys import FakeEvent, FakeQuartz

SHIFT = 1 << 17


class SessionWithModifiers(FakeQuartz):
    """A session where a new pointer event carries the modifiers of the last key posted, as macOS builds it."""

    kCGEventFlagMaskShift = SHIFT

    def CGEventCreateMouseEvent(self, src: None, kind: int, pos: tuple[float, float], button: int) -> FakeEvent:
        event = super().CGEventCreateMouseEvent(src, kind, pos, button)
        event.data["flags"] = self.posted[-1].data["flags"] if self.posted else 0
        return event


@pytest.fixture
def session(keyboard_guard: object) -> Iterator[SessionWithModifiers]:
    fake = SessionWithModifiers()
    events.use_keyboard(fake, pause=lambda seconds: None)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


@pytest.mark.parametrize("point", [
    lambda: keys.drag(10.0, 10.0, 10.0, 90.0, ms=0, steps=3),
    lambda: keys.click(10.0, 10.0, settle_s=0.0),
    lambda: keys.move_pointer(10.0, 10.0),
], ids=["drag", "click", "move"])
def test_the_pointer_after_a_combo_with_shift_does_not_add_to_the_selection(
        session: SessionWithModifiers, point: Callable[[], object]) -> None:
    keys.press("shift+down")
    combo = len(session.posted)

    point()

    assert [event.data["flags"] for event in session.posted[:combo]] == [SHIFT, SHIFT]
    assert {event.data["flags"] for event in session.posted[combo:]} == {0}


def test_a_wheel_event_built_after_a_combo_scrolls_instead_of_zooming(session: SessionWithModifiers) -> None:
    events.post(FakeEvent(flags=SHIFT))

    assert session.posted[0].data["flags"] == 0


def test_an_event_that_brings_its_own_state_keeps_it(session: SessionWithModifiers) -> None:
    events.post(FakeEvent(flags=SHIFT), flags=None)

    assert session.posted[0].data["flags"] == SHIFT
