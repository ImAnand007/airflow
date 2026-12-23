from __future__ import annotations

import time
from threading import Lock

import numpy
import pytest

from runtime import awaited, request
from runtime.actions import ParseError, parse_line
from runtime.clicktrail import PICTURE_NOTE
from runtime.moving import telling
from runtime.placing import telling as placed
from runtime.placing import words
from runtime.snapshot import Element
from tests.moving.worlds import LiveSession, page
from tests.placing.worlds import Kind, Stack
from tests.steering.test_line import WallClock

THINKING_IN_SECONDS = 0.6


class ListedPlaces(LiveSession):
    """A planner that takes the first of the places it is told, or looks when it is told none."""

    def __init__(self, world: Stack, turns: int, **made: object) -> None:
        lock = Lock()

        def draw(_: float) -> object:
            with lock:
                return world.capture()

        def press(combo: str) -> bool:
            with lock:
                return world.press(combo)

        super().__init__(*["look"] * turns, draw=draw, **made)
        self.world, self.lines = world, []
        self.ex._press = press
        self.brain.on_asked = self.answer

    def answer(self) -> None:
        notes = self.brain.turns[-1]["notes"]
        lines = [line.split(":")[0] for line in notes[-1].splitlines() if line.startswith("place #")]
        time.sleep(THINKING_IN_SECONDS)
        self.lines += lines[:1]
        self.brain.replies[0:1] = [f"{lines[0]}\nlook" if lines and len(self.brain.replies) > 1 else "done"]


@pytest.mark.parametrize("line", ["place #1 350 0", "place #1 350 3 480 1"])
def test_a_line_that_places_is_read_and_written_the_same_way(line: str) -> None:
    action = parse_line(line)

    assert action.line() == line and action.start is None


@pytest.mark.parametrize("line", ["place #1", "place #1 350", "place 350 1", "place #1 350 1 480", "place #1 left"])
def test_a_line_with_no_whole_place_is_refused(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_the_planner_is_told_where_it_fits_and_its_lines_land_there() -> None:
    world = Stack(Kind(rows_a_second=3.0), 1, WallClock())
    session = ListedPlaces(world, 4)

    session.handle("play the game", "en")

    turns = session.brain.turns
    told = [line for turn in turns for line in turn["history"] if line.startswith("place")]
    hint = telling.hint(turns[1]["notes"])
    assert len(session.lines) >= 2 and " landed where asked" in told[0] and "0 of" not in told[0] and "the pile by column now" in told[0]
    assert "Now comes" in turns[0]["notes"][-1] and ", and after it" in turns[1]["notes"][-1]
    assert session.lines[1] in hint and len(world.landed) >= 3


def test_an_activity_is_placed_for_from_the_start_when_the_first_answer_would_come_too_late() -> None:
    world = Stack(Kind(rows_a_second=10.0), 4, WallClock())
    session = ListedPlaces(world, 2)
    landed: list[int] = []
    session.brain.on_asked = lambda: (landed.append(len(world.landed)), session.answer())[1]

    session.handle("play the game", "en")

    assert landed[0] >= 1 and world.sent


def test_nothing_is_placed_with_no_line_for_it_where_the_request_asks_for_no_activity() -> None:
    world = Stack(Kind(rows_a_second=6.0), 4, WallClock())
    session = ListedPlaces(world, 2)
    session.brain.on_asked = lambda: time.sleep(THINKING_IN_SECONDS)

    session.handle("tell me what this shows", "en")

    assert world.sent == []


def test_a_window_where_things_came_down_is_never_offered_to_be_steered() -> None:
    read = words.of_nothing(numpy.zeros((20, 10), dtype=bool), (0, 320), 0)
    hint = telling.hint([f"{PICTURE_NOTE} #1. {telling.MOVES} {read}"])

    assert "place #N x t" in hint and "steer" not in hint and "Nothing was seen to come down" in read


def test_no_key_is_sent_after_the_request_is_over() -> None:
    world = Stack(Kind(rows_a_second=6.0), 2, WallClock())
    ListedPlaces(world, 2).handle("play the game", "en")
    sent = len(world.sent)
    time.sleep(1.0)

    assert sent and len(world.sent) == sent


def test_nothing_is_placed_while_a_text_field_has_the_keyboard() -> None:
    world = Stack(Kind(), 3, WallClock())
    field = Element(2, "AXTextField", "textfield", "Name", frame=[900.0, 20.0, 80.0, 30.0], in_web=True, focused=True,
                    handle="name")

    ListedPlaces(world, 2, shown=page(field)).handle("play the game", "en")

    assert world.sent == []


def test_the_places_are_lines_to_choose_from_and_nothing_asks_to_wait_for_a_condition() -> None:
    read = words.COMES_DOWN.format(columns=10, rows=20, left=0, right=320)
    note = f"{PICTURE_NOTE} #1. {telling.MOVES} {read}\nplace #1 350 1: 0 full rows"
    asked = "clear three rows before it ends, and press start when the light turns green"

    message, plain = (request.user_message("en", asked, page(), [], notes=[each], cloud=True) for each in (note, "nothing"))

    assert placed.hint(note) in message and "place #1 350 1\n" in message
    assert awaited.STAY_ON_WATCH in plain and awaited.STAY_ON_WATCH not in message


def test_steps_too_slow_to_be_seen_as_motion_are_found_once_one_came_while_a_reply_was_planned() -> None:
    world = Stack(Kind(rows_a_second=1.5), 51, WallClock())
    session = ListedPlaces(world, 5)

    def look_until_told() -> None:
        is_told = telling.is_placed(session.brain.turns[-1]["notes"])
        session.answer() if is_told else time.sleep(1.0)

    session.brain.on_asked = look_until_told

    session.handle("play the game", "en")

    assert session.lines and world.landed
