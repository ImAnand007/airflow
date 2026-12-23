from __future__ import annotations

import time
from dataclasses import replace
from threading import Lock

import pytest

from runtime import request
from runtime.actions import ParseError, parse_line
from runtime.aiming import telling as aiming
from runtime.aiming.enums import Outcome
from runtime.clicktrail import PICTURE_NOTE
from runtime.moving import telling
from runtime.moving.words import MEASURED
from runtime.snapshot import Element
from tests.aiming.worlds import COLORS, MIDDLE, Hanging, Kind
from tests.moving.worlds import LiveSession, page
from tests.steering.test_line import WallClock

TOP_OF_THE_SURFACE = 120
FIRST = f"aim #1 {MIDDLE[0] + 6:.0f} {MIDDLE[1] - TOP_OF_THE_SURFACE - 4:.0f} 640 200"
CLICKED = 'press #1 660 500 (canvas "drawing")   -> clicked on the point'
GAME = "play the game until the board is clear"
TOLD = f"{PICTURE_NOTE} #1. {telling.MOVES} {aiming.words.HOLDS.format(middle='660 630', number=9)}"


class ListedWays(LiveSession):
    """A planner that names a first point itself, and from then on takes the first way it is told."""

    def __init__(self, world: Hanging, turns: int, let_go: str = "up", **made: object) -> None:
        lock = Lock()

        def draw(_: float) -> object:
            with lock:
                return world.capture()

        def press(combo: str) -> bool:
            with lock:
                return world.press(combo)

        super().__init__(*["look"] * turns, draw=draw, slow_turns=0, **made)
        self.world, self.listed = world, []
        self.ex._press = press
        self.brain.on_asked = lambda: self.answer(let_go)

    def answer(self, let_go: str) -> None:
        note = self.brain.turns[-1]["notes"][-1]
        options = aiming.words.lines_in(note)
        self.listed += options[:1]
        time.sleep(0.4)
        lines = [f"{line}\nkey {let_go}" for line in (options or [[FIRST]])[0]]
        self.brain.replies[0:1] = ["\n".join([*lines, "look"]) if len(self.brain.replies) > 1 else "done"]


@pytest.mark.parametrize("line", ["aim #1 660 630 500 200"])
def test_a_line_that_aims_is_read_and_written_the_same_way(line: str) -> None:
    assert parse_line(line).line() == line and parse_line(line).start == (660, 630)


@pytest.mark.parametrize("line", ["aim #1", "aim #1 660 630", "aim 660 630 500 200", "aim #1 660 630 500", "aim #1 1 2 3 4 5 6"])
def test_a_line_with_no_middle_or_no_point_is_refused(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_after_the_first_aim_the_planner_is_told_the_ways_and_its_lines_let_go_there() -> None:
    world = Hanging(Kind(is_textured=False), 11, WallClock())
    session = ListedWays(world, 5)

    session.handle(GAME, "en")

    history = session.brain.turns[-1]["history"]
    assert world.shots >= 3 and len(session.listed) >= 2
    assert sum("it points to" in line for line in history if line.startswith("aim")) >= 3


def test_a_key_that_lets_nothing_go_is_followed_by_another_at_once_and_the_one_that_works_is_told() -> None:
    world = Hanging(Kind(is_textured=False, trigger=("up",), goes_after=9.0), 12, WallClock())
    session = ListedWays(world, 4, let_go="space")

    session.handle(GAME, "en")

    notes = [turn["notes"][-1] for turn in session.brain.turns]
    assert world.shots >= 3 and aiming.words.LETS_GO.format(key="up") in notes[-1]
    assert "enter" not in world.sent and world.sent.count("up") >= 3


def test_what_no_key_lets_go_is_told_as_still_held_and_each_key_is_tried_once_with_no_line_for_it() -> None:
    world = Hanging(Kind(is_textured=False, trigger=("w",)), 15, WallClock())
    session = ListedWays(world, 4, let_go="space")

    session.handle(GAME, "en")

    notes = [turn["notes"][-1] for turn in session.brain.turns]
    assert any(aiming.words.STILL_HELD in note for note in notes)
    assert [world.sent.count(key) for key in ("up", "down")] == [1, 1]


def test_after_an_aim_that_found_nothing_the_line_stays_and_nothing_is_offered_to_be_steered() -> None:
    failed = f"aim #1 660 630 500 200   -> stale: {aiming.words.WHY_NOT[Outcome.NOTHING].format(middle='660 630')}"
    moving = f"{PICTURE_NOTE} #1. {telling.MOVES}"

    after = request.user_message("en", GAME, page(), [failed], notes=[moving], cloud=True)
    crawling = request.user_message("en", GAME, page(), [failed], notes=[f"{moving} {MEASURED} something goes left"], cloud=True)

    assert aiming.AGAIN in after and aiming.AIM in after and "steer #N" not in after
    assert "steer #N" in crawling


def test_nothing_is_aimed_while_a_text_field_has_the_keyboard() -> None:
    world = Hanging(Kind(), 13, WallClock())
    field = Element(2, "AXTextField", "textfield", "Name", frame=[900.0, 20.0, 80.0, 30.0], in_web=True, focused=True,
                    handle="name")

    ListedWays(world, 3, shown=page(field)).handle(GAME, "en")

    assert world.sent == []


@pytest.mark.parametrize(("history", "is_told"), [
    ([CLICKED, "look", CLICKED, "look"], True),
    ([CLICKED, "look"], False),
    ([CLICKED, "key up", CLICKED], False),
    ([CLICKED, "press #1 200 300   -> clicked on the point"], False),
    ([CLICKED, "Nothing changed at that point, but something else did.", "press #1 200 300", "Nothing changed at that point"], True),
])
def test_clicks_that_got_nowhere_are_told_until_a_key_was_tried(history: list[str], is_told: bool) -> None:
    advice = aiming.advice(history, [f"{PICTURE_NOTE} #1."], is_activity=True)

    assert (aiming.KEYS in advice) is is_told and aiming.AIM in advice


@pytest.mark.parametrize(("text", "history", "note"), [
    ("open the settings", [], f"{PICTURE_NOTE} #1."),
    (GAME, ["steer #1 200 300   -> it got to 1 of 1 points"], f"{PICTURE_NOTE} #1."),
    (GAME, [], f"{PICTURE_NOTE} #1. {telling.MOVES} {telling.STEERED}"),
    (GAME, [], "a page that says something"),
])
def test_to_aim_is_offered_only_where_it_may_be_of_use(text: str, history: list[str], note: str) -> None:
    message = request.user_message("en", text, page(), history, notes=[note], cloud=True)

    assert "aim #N" not in message


def test_the_ways_are_blocks_of_lines_to_copy_and_nothing_is_offered_to_be_steered() -> None:
    first, second = "aim #1 660 630 500 200", "aim #1 660 630 700 210"
    note = (f"{TOLD} {aiming.words.LETS_GO.format(key='up')} {aiming.words.REACHED}\n"
            f"{first}{aiming.words.THEN}{second}: comes to lie at 500 200, touches 2 of its color")

    message = request.user_message("en", GAME, page(), [], notes=[note], cloud=True)

    assert f"{first}\nkey up\n{second}\nkey up\n" in message.split("Command")[1] and "steer #N" not in message


def test_a_way_that_is_not_open_any_more_gives_its_place_to_the_best_one_and_it_is_told() -> None:
    world = Hanging(Kind(is_textured=False), 18, WallClock())
    session = ListedWays(world, 4)
    answer = session.brain.on_asked

    def answer_and_change() -> None:
        answer()
        if len(session.listed) == 1:
            world.held, world.hung = COLORS[3], {(3, 0): COLORS[3], (4, 0): COLORS[3], (0, 0): COLORS[4], (7, 0): COLORS[1]}

    session.brain.on_asked = answer_and_change

    session.handle(GAME, "en")

    history = [line for turn in session.brain.turns for line in turn["history"]]
    assert any("was no longer open" in line for line in history) and (3, 0) not in world.hung


def test_a_key_that_worked_and_does_nothing_any_more_is_not_sent_for_ever() -> None:
    world = Hanging(Kind(is_textured=False, trigger=("up",)), 16, WallClock())
    session = ListedWays(world, 5, let_go="up")
    answer = session.brain.on_asked

    def answer_and_break() -> None:
        world.kind = replace(world.kind, trigger=("up",) if len(session.brain.turns) < 3 else ("w",))
        answer()

    session.brain.on_asked = answer_and_break

    session.handle(GAME, "en")

    assert world.shots >= 2 and world.sent.count("up") <= 14
