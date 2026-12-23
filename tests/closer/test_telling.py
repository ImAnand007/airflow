from __future__ import annotations

import pytest

from runtime.closer import telling
from runtime.moving.telling import MOVES
from runtime.pictureencoding import Picture
from runtime.progress.messages import CHANGED_ELSEWHERE, NO_EFFECT, TEXT_CHANGED
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot

SURFACE = Element(1, "AXImage", "canvas", "", frame=[0.0, 0.0, 900.0, 600.0], in_web=True)
DRAWN = Snapshot(app={"name": "Board"}, elements=[SURFACE])
PICTURED = Picture("", 1, 900, 600, 0.0).note()
MISSED = ['press #1 40 50 (canvas "the whole window")   -> clicked on the point', NO_EFFECT]


def message(history: list[str], notes: list[str], request: str = "press the small icon", *, cloud: bool = True) -> str:
    return user_message("en", request, DRAWN, history, notes=notes, cloud=cloud, pictured=tuple(SURFACE.frame))


def test_a_click_on_a_point_that_came_to_nothing_tells_how_to_look_closer() -> None:
    assert telling.HOW in message(MISSED, [PICTURED])


@pytest.mark.parametrize("history", [
    [], [MISSED[0], TEXT_CHANGED], [MISSED[0], CHANGED_ELSEWHERE], ["press #4", NO_EFFECT], ["key enter", NO_EFFECT],
    [*MISSED, "key enter", TEXT_CHANGED],
])
def test_nothing_is_said_of_it_when_no_point_was_missed(history: list[str]) -> None:
    assert telling.HOW not in message(history, [PICTURED])


@pytest.mark.parametrize("notes", [[], ["Page text of a letter"], [f"{PICTURED} {MOVES}"]])
def test_nothing_is_said_of_it_without_a_picture_that_stays(notes: list[str]) -> None:
    assert telling.HOW not in message(MISSED, notes)


def test_a_game_is_not_told_to_look_closer() -> None:
    assert telling.HOW not in message(MISSED, [PICTURED], "play a game of chess")


def test_a_planner_on_this_mac_is_not_told() -> None:
    assert telling.HOW not in message(MISSED, [PICTURED], cloud=False)
