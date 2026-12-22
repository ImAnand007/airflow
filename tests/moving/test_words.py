from __future__ import annotations

import re

import pytest

from runtime.moving import words
from runtime.moving.schema import Mover
from tests.moving.worlds import SPEED_IN_POINTS, LiveSession, Worm, crawling, quiet

SHOWN = (100.0, 50.0, 800.0, 600.0)
DOWN = Mover(front=(300.0, 250.0), size=(8.0, 40.0), velocity=(0.0, 120.0), at=10.0)
ASLANT = Mover(front=(500.0, 400.0), size=(20.0, 20.0), velocity=(-150.0, -200.0), at=10.0)
FRONT = re.compile(r"its front is at (\d+) (\d+) going (\w+)")


def test_one_thing_is_told_with_its_speed_and_where_it_will_be_in_points_of_the_picture() -> None:
    assert words.of([DOWN], SHOWN, 10.0, 10.8) == (
        "Measured on this Mac: something 8 wide and 40 high goes down at 120 points a second. "
        "When your first line runs, its front is at 200 296 going down.")


def test_several_things_are_told_apart_by_where_they_are() -> None:
    said = words.of([DOWN, ASLANT], SHOWN, 10.0, 11.0)

    assert "8 wide and 40 high, around 200 180 in the picture, goes down at 120" in said
    assert "goes left and up at 250 points a second. When your first line runs, its front is at 250 150" in said


def test_what_will_be_gone_is_told_so_and_what_is_not_in_the_picture_is_not_told() -> None:
    assert words.THEN_GONE in words.of([DOWN], SHOWN, 10.0, 14.0)
    assert words.of([DOWN], (400.0, 50.0, 100.0, 100.0), 10.0, 10.8) == ""
    assert words.of([], SHOWN, 10.0, 10.8) == ""


def test_a_task_is_told_where_what_moves_is_when_its_first_line_runs() -> None:
    session = LiveSession("key down\nlook", "key left\nlook", "done", slow_turns=2)

    session.handle("steer it to the exit", "en")

    told = FRONT.search(session.brain.turns[1]["notes"][-1])
    asked_at, ran_at = session.brain.turns[1]["at"], session.ex.ran[1][2]
    assert told is not None and told[3] == "right"
    left, _, right, _ = crawling(ran_at - session.pixels.started).getbbox()
    late_in_points = SPEED_IN_POINTS * 0.35          # the fakes answer at another pace than the turn before
    assert ran_at > asked_at and int(told[1]) == pytest.approx(right, abs=late_in_points + (right - left))


def test_what_a_reply_turned_is_measured_on_its_new_way_while_the_next_turn_opens() -> None:
    worm = Worm(300.0, 300.0, "right")
    session = LiveSession("key down\nlook", "key down\nlook", "done", draw=worm.draw)
    session.ex.on_line = lambda action: worm.steer(action.text) if action.verb == "key" else None
    pump = session.reader.pump
    session._read_front = session._window_only = lambda heard=None: (pump(0.8), session.shown)[1]

    session.handle("steer it to the exit", "en")

    told = FRONT.search(session.brain.turns[2]["notes"][-1])
    assert told is not None and told[3] == "down"


def test_nothing_is_measured_in_a_quiet_window() -> None:
    session = LiveSession("key down\nlook", "key left\nlook", "done", draw=quiet)

    session.handle("move it to the left", "en")

    assert not any(words.MEASURED in " ".join(turn["notes"]) for turn in session.brain.turns)
