from __future__ import annotations

import pytest

from runtime import cellbox, keys
from runtime.progress.effectmark import CHOSEN
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot

APP = {"name": "Sheets", "pid": 3}


def window(value: str, kind: str = "textfield", **attributes: object) -> Snapshot:
    box = Element(7, "AXTextField", kind, "", value=value, handle="box", **attributes)

    return Snapshot(app=dict(APP), window="Budget", elements=[Element(1, "AXButton", "button", "Bold", handle="b"), box])


@pytest.mark.parametrize("value", ["A1", "B12", "AZ1048576", "A1:B4", "B:B", "3:3"])
def test_a_planner_shown_the_box_of_what_is_selected_is_told_to_reach_cells_by_address(value: str) -> None:
    told = user_message("en", "put 5 in C3", window(value), [])

    assert cellbox.REACH_BY_ADDRESS.format(id=7, next=cellbox.SELECT_FIRST) in told and 'type #7 "B5"' in told


@pytest.mark.parametrize("screen", [
    window("A"), window("2027"), window("Room B12"), window("a1"), window(""), window("A1", kind="textarea"),
    window("A1:"), window("A1", enabled=False), window("A1", secure=True), None])
def test_any_other_field_says_nothing_about_cells(screen: Snapshot | None) -> None:
    assert cellbox.hint(screen, ",") == ""


def test_a_field_named_as_an_hour_is_not_the_box_of_the_selected_rows() -> None:
    hour = Element(1, "AXTextField", "textfield", "Start", value="10:30", handle="hour")

    assert not cellbox.holds_an_address(hour)


@pytest.mark.parametrize(("labels", "is_told"), [
    (["A1 Month", "B1 Sales", "A2", "B2 100"], True), (["A1", "B1"], False),
    (["January", "February", "March", "April"], False)])
def test_a_planner_shown_cells_named_by_their_address_is_told_to_press_them_by_id(
        labels: list[str], is_told: bool) -> None:
    cells = [Element(number, "AXCell", "cell", label, handle=label) for number, label in enumerate(labels, start=1)]
    screen = Snapshot(app=dict(APP), window="Budget", elements=cells)

    assert (cellbox.REACH_BY_ID in cellbox.hint(screen, ",")) is is_told


def test_a_planner_shown_a_sheet_is_told_to_fill_a_column_in_one_line() -> None:
    told = user_message("en", "add a column with twice each price", window("C1"), [])

    assert r'type "=B2*2\n=B3*2\n=B4*2", then key enter' in told


INSERTED = f'press menuitem "Insert 1 row above"   -> {CHOSEN}'


@pytest.mark.parametrize(("history", "goes_on"), [
    ([INSERTED], True), ([INSERTED, "look   -> a picture is attached to this turn"], True),
    ([f'{INSERTED}   -> brought up: button "Saving"', "The window or dialog changed."], True),
    ([INSERTED, 'type "sugar"'], False), ([], False)])
def test_a_planner_that_just_chose_from_a_menu_of_a_sheet_is_not_told_how_to_do_it_again(
        history: list[str], goes_on: bool) -> None:
    told = user_message("en", "insert a row above tea with sugar", window("A4"), history)

    assert (cellbox.GO_ON in told, cellbox.SELECT_FIRST in told) == (goes_on, not goes_on)


@pytest.mark.parametrize(("mark", "marks_of_the_system", "other_marks"), [
    (",", ('type "=B2*1,5", never "=B2*1.5"', "=SUM(B2;C2)"), ("=B2*1.5", "=SUM(B2,C2)")),
    (".", ('type "=B2*1.5", never "=B2*1,5"', "=SUM(B2,C2)"), ("=B2*1,5", "=SUM(B2;C2)"))])
def test_a_formula_is_planned_with_the_marks_of_the_system_and_with_the_other_ones_if_the_cells_show_an_error(
        mark: str, marks_of_the_system: tuple[str, ...], other_marks: tuple[str, ...]) -> None:
    first, _, on_an_error = cellbox.hint(window("C1"), mark).partition("If the cells show an error, use the other marks:")

    assert all(written in first for written in marks_of_the_system)
    assert all(written in on_an_error for written in other_marks)


@pytest.mark.parametrize("history", [
    ['type "=B2*1.21"', 'type "=B2*1.27"'],
    ['type "=B2*1,1"', 'type "=B2*1,15"'],
    ['type "=B2*1.21"   -> stale: planned on an earlier read of the screen', 'type "=B2*1.21"'],
    ['type "=B2*1,21"   -> failed: the focused field did not take the text', 'type "=B2*1,21"']])
def test_what_was_typed_before_never_changes_the_marks_the_planner_is_told(history: list[str]) -> None:
    told = user_message("en", "raise each price", window("C1"), [*history, "key enter"])

    assert told.endswith(cellbox.hint(window("C1"), keys.decimal_separator()))


def test_the_marks_are_told_only_with_a_sheet_in_front() -> None:
    told = user_message("en", "raise each price", window("Room B12"), [])

    assert "marks of the system" not in told
