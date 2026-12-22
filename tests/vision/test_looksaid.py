from __future__ import annotations

import pytest

from runtime import historyprivacy, look
from runtime.snapshot import Snapshot
from tests.vision.test_look import bare_window, seeing as seeing, session_on


def test_a_look_at_an_open_menu_says_that_its_items_are_in_the_list() -> None:
    menu = Snapshot({"pid": 1}, context_menu=True)

    assert look.outcome(None, menu) == look.MENU_IS_LISTED
    assert look.outcome(None, Snapshot({"pid": 1})) == look.NOT_TAKEN
    assert look.outcome(object(), menu) == look.ATTACHED


def test_what_a_look_got_is_told_to_a_planner_that_only_gets_controls() -> None:
    line = f"look   -> {look.MENU_IS_LISTED}"

    assert historyprivacy.PlannerHistory([line], controls=True).view() == [line]


def test_a_look_once_every_picture_was_taken_is_not_told_as_looking_turned_off(
        monkeypatch: pytest.MonkeyPatch, seeing: None) -> None:
    session, planner = session_on(monkeypatch, bare_window, ["look", "look", "done"])
    monkeypatch.setattr(look.PictureBudget, "is_spent", property(lambda budget: budget.taken > 0))

    session.handle("open settings", "en")

    assert planner.turns[1]["history"][-1] == f"look   -> {look.ALL_TAKEN}"
