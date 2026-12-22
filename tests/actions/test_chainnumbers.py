from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action, parse_line
from runtime.revision import followed, is_same_element
from runtime.snapshot import Element, Snapshot
from tests.actions.test_chainselection import APP, PAGE, follows

ITEM = Element(1, "AXButton", "button", "Cancel notification", handle="item", in_web=True)
ADD = Element(2, "AXButton", "button", "Add people", handle="add", frame=[0.0, 40.0, 80.0, 20.0], in_web=True)
SEND = Element(3, "AXButton", "button", "Reply", handle="reply", frame=[0.0, 80.0, 80.0, 20.0], in_web=True)
WITH_MENU = Snapshot(APP, "Board", [ITEM, ADD, SEND], binding=PAGE)


def without_menu(*elements: Element) -> Snapshot:
    """The page once the menu over it closed: every control after it has another number."""
    return Snapshot(APP, "Board", [replace(element, id=number) for number, element in enumerate(elements, 1)], binding=PAGE)


def test_a_press_runs_after_the_key_that_closed_a_menu_and_renumbered_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    assert follows(WITH_MENU, without_menu(ADD, SEND), "key escape", "press #2")

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert not follows(WITH_MENU, without_menu(ADD, SEND), "key escape", "press #2")


@pytest.mark.parametrize("changed", [
    replace(ADD, label="Remove people"), replace(ADD, handle="another"), replace(ADD, enabled=False)])
def test_a_press_does_not_follow_a_control_that_is_another_one(changed: Element) -> None:
    assert not follows(WITH_MENU, without_menu(changed, SEND), "key escape", "press #2")


@pytest.mark.parametrize(("line", "now"), [("press #2", "press #1"), ("drag #3 #2", "drag #2 #1")])
def test_a_line_takes_the_numbers_its_controls_have_now(line: str, now: str) -> None:
    fresh = without_menu(ADD, SEND)
    moved = followed(WITH_MENU, fresh, parse_line(line))

    assert moved is not None and moved.line() == now
    assert not is_same_element(WITH_MENU, fresh, parse_line(line))


def test_a_line_whose_control_is_gone_is_not_followed_to_what_took_its_number() -> None:
    assert followed(WITH_MENU, without_menu(ADD, SEND), Action("press", target=1)) is None
