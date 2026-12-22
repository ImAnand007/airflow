from __future__ import annotations

import pytest

from runtime.progress.effectmark import CHOSEN
from runtime.snapshot import Element, Snapshot
from tests.support.longtask_fakes import BoardSession, Planner


class MenuSession(BoardSession):
    """A window whose first control has a menu of its own with one item."""

    def _read_front(self, heard: object) -> Snapshot:
        shown = super()._read_front(heard)
        if self.ex.ran == ["menu #1"]:
            shown.context_menu = True
            shown.elements.append(Element(12, "AXMenuItem", "menuitem", "Rename", handle="rename"))
        return shown


def test_a_menu_line_that_opened_a_menu_ends_the_round():
    planner = Planner(["menu #1\nkey escape\ncopy #1\ndone", "done"])

    session = BoardSession(planner)
    session.handle("open its menu", "en")

    assert session.ex.ran == ["menu #1"]
    assert len(planner.turns) == 2


def test_a_menu_line_the_plan_ends_on_finishes_the_request():
    planner = Planner(["menu #1\ndone", "done"])

    session = BoardSession(planner)
    session.handle("open its menu", "en")

    assert session.ex.ran == ["menu #1"]
    assert len(planner.turns) == 1


def test_an_item_that_the_menu_has_is_pressed_in_the_same_round() -> None:
    planner = Planner(['menu #1\npress menuitem "Rename"\ndone', "done"])

    session = MenuSession(planner)
    session.handle("rename it", "en")

    assert session.ex.ran == ["menu #1", "press #12"]
    assert len(planner.turns) == 1


def test_an_item_pressed_in_the_round_of_its_menu_is_told_as_chosen() -> None:
    planner = Planner(['menu #1\npress menuitem "Rename"', "done"])

    MenuSession(planner).handle("rename it", "en")

    assert planner.turns[1]["history"][-1] == f'press menuitem "Rename"   -> {CHOSEN}'


@pytest.mark.parametrize("line", ['press menuitem "Move"', 'press button "Control 2"', 'run "rename"'])
def test_anything_the_menu_does_not_have_ends_the_round_at_once(line: str) -> None:
    planner = Planner([f"menu #1\n{line}", "done"])

    session = MenuSession(planner)
    report = session.handle("move it", "en")

    assert session.ex.ran == ["menu #1"]
    assert [entry["line"] for entry in report.actions] == ["menu #1"]
    assert len(planner.turns) == 2
