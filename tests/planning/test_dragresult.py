from __future__ import annotations

import pytest

from runtime import dragresult
from runtime.clicktrail import PICTURE_NOTE
from runtime.progress.messages import CONTROLS_CHANGED
from runtime.request import user_message

PICTURED = ["a page", f"{PICTURE_NOTE} #9 as it is now"]
DRAGGED = 'drag #9 830 284 830 334 (canvas "the whole window")'


@pytest.mark.parametrize("history", [
    [DRAGGED], ["drag #9 830 284 830 334"], [f'{DRAGGED}   -> brought up: button "Saving"', CONTROLS_CHANGED]])
def test_a_planner_that_just_dragged_in_a_picture_is_told_to_compare_and_to_undo_a_resize_or_a_turn(history: list[str]) -> None:
    told = user_message("en", "move the title down", None, history, notes=PICTURED)

    assert told.endswith(dragresult.COMPARE_FIRST) and "turned over instead of only moving" in told and "key cmd+z" in told


@pytest.mark.parametrize("history", [
    [], [DRAGGED, "key cmd+z", CONTROLS_CHANGED], ["drag #3 #4"], ["drag #3 -30 40"],
    ["drag #9 830 284 830 334   -> stale: planned on an earlier read"],
    ["drag #9 830 284 830 334   -> failed: a point is outside the element"]])
def test_nothing_is_said_when_the_last_action_dragged_nothing_between_two_points(history: list[str]) -> None:
    assert dragresult.hint(history, PICTURED) == ""


@pytest.mark.parametrize("notes", [None, [], ["a page"], [*PICTURED, "a page"]])
def test_nothing_is_said_without_a_new_picture_to_compare(notes: list[str] | None) -> None:
    assert dragresult.hint([DRAGGED], notes) == ""


@pytest.mark.parametrize("command", ["make the photo twice as big", "rotate the arrow"])
def test_a_resize_or_a_turn_that_the_command_asks_for_is_not_undone(command: str) -> None:
    told = user_message("en", command, None, [DRAGGED], notes=PICTURED)

    requested, undone = told.index("asks to change its size or to turn it, go on"), told.index("key cmd+z")
    assert requested < told.index("If it only had to move") < undone
