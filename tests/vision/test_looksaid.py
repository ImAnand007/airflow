from __future__ import annotations

from runtime import historyprivacy, look
from runtime.snapshot import Snapshot


def test_a_look_at_an_open_menu_says_that_its_items_are_in_the_list() -> None:
    menu = Snapshot({"pid": 1}, context_menu=True)

    assert look.outcome(None, menu) == look.MENU_IS_LISTED
    assert look.outcome(None, Snapshot({"pid": 1})) == look.NOT_TAKEN
    assert look.outcome(object(), menu) == look.ATTACHED


def test_what_a_look_got_is_told_to_a_planner_that_only_gets_controls() -> None:
    line = f"look   -> {look.MENU_IS_LISTED}"

    assert historyprivacy.PlannerHistory([line], controls=True).view() == [line]
