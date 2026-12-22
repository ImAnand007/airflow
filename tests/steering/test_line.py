from __future__ import annotations

import time

import pytest

from runtime.actions import ParseError, parse_line
from runtime.moving import telling
from runtime.snapshot import Element
from tests.moving.worlds import LiveSession, page
from tests.steering.worlds import FRAME, Crawler, Kind

ONE_AND_TWO = "steer #1 350 480 700 200"


class WallClock:
    """The clock of the computer, for a world that goes on while the session works."""

    @property
    def now(self) -> float:
        return time.monotonic()

    @now.setter
    def now(self, _: float) -> None:
        return None


def steered(world: Crawler, *replies: str, **made: object) -> LiveSession:
    session = LiveSession(*replies, draw=lambda _: world.capture().resize((1324, 868)), **made)
    session.ex.pressed = []

    def press(combo: str) -> bool:
        session.ex.pressed.append(combo)
        return world.press(combo)

    session.ex._press = press

    return session


def line_to(world: Crawler) -> str:
    """The line for the target of a world, counted from the surface, 120 points under the top of the window."""
    x, y = world.center_of(world.target)

    return f"steer #1 {round(x * 1324 / FRAME[2])} {round(y * 868 / FRAME[3] - 120)}"


@pytest.mark.parametrize("line", ["steer #1 350 480", ONE_AND_TWO])
def test_a_line_that_steers_is_read_and_written_the_same_way(line: str) -> None:
    assert parse_line(line).line() == line


def test_the_points_of_a_line_keep_their_order() -> None:
    assert parse_line("steer #1 350, 480, 700, 200").points == ((350, 480), (700, 200))


@pytest.mark.parametrize("line", ["steer #1", "steer 350 480", "steer #1 350", "steer #1 350 480 700", "steer #1 left"])
def test_a_line_with_no_whole_point_is_refused(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_one_line_takes_it_to_its_target_and_the_planner_is_told() -> None:
    world = Crawler(Kind(cell=10, speed=100, has_blocks=False), 18, WallClock())
    session = steered(world, "look", line_to(world), "done")

    session.handle("take it to the green square", "en")

    turns = session.brain.turns
    assert world.eaten == 1 and not world.is_dead
    assert any("it got to 1 of 1 points" in line for line in turns[2]["history"])
    assert telling.STEERED in turns[2]["notes"][-1] and telling.hint(turns[2]["notes"]) == telling.STEER


def test_no_key_is_sent_after_the_request_is_over() -> None:
    world = Crawler(Kind(cell=10, speed=100, has_blocks=False), 38, WallClock())
    session = steered(world, "look", line_to(world), "done")

    session.handle("take it to the green square", "en")
    sent = len(session.ex.pressed)
    time.sleep(0.3)

    assert len(session.ex.pressed) == sent


def test_nothing_is_steered_while_a_text_field_has_the_keyboard() -> None:
    world = Crawler(Kind(cell=10, speed=100, has_blocks=False), 3, WallClock())
    field = Element(2, "AXTextField", "textfield", "Name", frame=[900.0, 20.0, 80.0, 30.0], in_web=True, focused=True,
                    handle="name")
    session = steered(world, "look", line_to(world), "done", shown=page(field))

    session.handle("take it to the green square", "en")

    assert session.ex.pressed == []
