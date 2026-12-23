from __future__ import annotations

import pytest

from runtime.closer import telling
from runtime.moving.telling import MOVES
from runtime.pictureencoding import Picture
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot
from runtime.vision import settings

SURFACE = Element(1, "AXImage", "canvas", "", frame=[0.0, 0.0, 900.0, 600.0], in_web=True)
NAMED = [Element(number, "AXButton", "button", f"Tool {number}", frame=[0.0, 0.0, 20.0, 20.0])
         for number in range(2, 3 + settings()["min_elements"])]
DRAWN = Snapshot(app={"name": "Board"}, elements=[SURFACE, *NAMED])
LISTED = Snapshot(app={"name": "Board"}, elements=NAMED)
PICTURED = Picture("", 1, 900, 600, 0.0).note()


def message(snapshot: Snapshot, notes: list[str], request: str = "what does the small label say", *,
            is_drawn: bool = False, cloud: bool = True) -> str:
    return user_message("en", request, snapshot, [], notes=notes, cloud=cloud,
                        pictured=tuple(SURFACE.frame) if is_drawn else None)


def test_a_drawn_surface_tells_how_to_look_closer() -> None:
    assert telling.HOW in message(DRAWN, [PICTURED], is_drawn=True)


def test_a_window_with_almost_no_names_tells_how_to_look_closer() -> None:
    assert telling.HOW in message(Snapshot(app={"name": "Board"}, elements=NAMED[:1]), [PICTURED])


@pytest.mark.parametrize("notes", [[], ["Page text of a letter"]])
def test_a_turn_without_a_picture_says_nothing_of_it(notes: list[str]) -> None:
    assert telling.HOW not in message(DRAWN, notes, is_drawn=True)


def test_a_window_that_lists_its_controls_says_nothing_of_it() -> None:
    assert telling.HOW not in message(LISTED, [PICTURED])


def test_what_moves_by_itself_leaves_no_time_to_look_closer() -> None:
    assert telling.HOW not in message(DRAWN, [f"{PICTURED} {MOVES}"], is_drawn=True)


def test_a_game_is_not_told_to_look_closer() -> None:
    assert telling.HOW not in message(DRAWN, [PICTURED], "play a game of chess", is_drawn=True)


def test_a_planner_on_this_mac_is_not_told() -> None:
    assert telling.HOW not in message(DRAWN, [PICTURED], is_drawn=True, cloud=False)
