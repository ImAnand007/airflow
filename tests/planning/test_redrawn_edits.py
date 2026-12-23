from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.progress import edits

BILL = Element(1, "AXCheckBox", "checkbox", "Billing for Joel", handle="first", in_web=True)
BUG = Element(2, "AXCheckBox", "checkbox", "Bug for Joel", handle="second", in_web=True)
MARKED = replace(BILL, handle="drawn anew", selected=True)


def page(*elements: Element, document: str = "inbox") -> Snapshot:
    return Snapshot(app={"bundle_id": "test", "pid": 1}, elements=list(elements), binding=Binding("window", page=document))


def pressed(before: Snapshot) -> edits.ControlEdit:
    edit = edits.build(parse_line("press #1"), before)
    assert edit is not None

    return edit


def test_a_mark_is_seen_on_the_control_the_page_drew_anew() -> None:
    edit = pressed(page(BILL, BUG))

    assert edit.appears(page(MARKED, BUG))
    assert not edit.appears(page(replace(MARKED, selected=False), BUG))


def test_a_control_drawn_anew_is_still_on_the_screen() -> None:
    edit = pressed(page(BILL, BUG))

    assert edits.shown([edit], page(MARKED, BUG)) == [edit]
    assert edits.shown([edit], page(BUG)) == []


@pytest.mark.parametrize("after", [
    page(MARKED, replace(MARKED, id=3, handle="another")), page(MARKED, document="settings"),
    page(replace(MARKED, in_web=False)), page(replace(MARKED, label="Billing for Ana")),
    page(replace(MARKED, kind="button")),
])
def test_another_control_is_not_taken_for_it(after: Snapshot) -> None:
    assert not pressed(page(BILL, BUG)).appears(after)


def test_one_of_two_with_the_same_name_is_only_known_by_itself() -> None:
    edit = pressed(page(BILL, replace(BILL, id=2, handle="second")))

    assert not edit.appears(page(MARKED))
    assert edit.appears(page(replace(BILL, selected=True)))
