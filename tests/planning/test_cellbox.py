from __future__ import annotations

import pytest

from runtime import cellbox
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot

APP = {"name": "Sheets", "pid": 3}


def window(value: str, kind: str = "textfield", **attributes: object) -> Snapshot:
    box = Element(7, "AXTextField", kind, "", value=value, handle="box", **attributes)

    return Snapshot(app=dict(APP), window="Budget", elements=[Element(1, "AXButton", "button", "Bold", handle="b"), box])


@pytest.mark.parametrize("value", ["A1", "B12", "AZ1048576"])
def test_a_planner_shown_the_box_of_the_current_cell_is_told_to_reach_cells_by_address(value: str) -> None:
    told = user_message("en", "put 5 in C3", window(value), [])

    assert told.endswith(cellbox.REACH_BY_ADDRESS.format(id=7)) and 'type #7 "B5"' in told


@pytest.mark.parametrize("screen", [
    window("A"), window("2027"), window("Room B12"), window("a1"), window(""), window("A1", kind="textarea"),
    window("A1", enabled=False), window("A1", secure=True), None])
def test_any_other_field_says_nothing_about_cells(screen: Snapshot | None) -> None:
    assert cellbox.hint(screen) == ""


@pytest.mark.parametrize(("labels", "is_told"), [
    (["A1 Month", "B1 Sales", "A2", "B2 100"], True), (["A1", "B1"], False),
    (["January", "February", "March", "April"], False)])
def test_a_planner_shown_cells_named_by_their_address_is_told_to_press_them_by_id(
        labels: list[str], is_told: bool) -> None:
    cells = [Element(number, "AXCell", "cell", label, handle=label) for number, label in enumerate(labels, start=1)]
    screen = Snapshot(app=dict(APP), window="Budget", elements=cells)

    assert (cellbox.hint(screen) == cellbox.REACH_BY_ID) is is_told
