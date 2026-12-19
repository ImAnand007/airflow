from __future__ import annotations

import pytest

import tests.support.axfakes as F
from runtime import axtree, controls, describe, widget
from runtime.actions import parse_line
from runtime.progress.screen import Screen


Nodes = dict[str, dict[str, object]]


def read(nodes: Nodes) -> axtree.Snapshot:
    """Capture the fake window through the vendored reader."""
    return axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=False)


def window(children: list[str]) -> Nodes:
    """Build a fake Finder window."""
    return {"app": {"AXFocusedWindow": "win", "AXMenuBar": None},
            "win": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Finder",
                    "AXFrame": [0, 0, 900, 600], "AXChildren": list(children)}}


def pop_up(value: object = "") -> Nodes:
    """Build a fake window whose only control is a Format pop-up."""
    nodes = window(["format"])
    nodes["format"] = {"AXRole": "AXPopUpButton", "AXTitle": "Format", "AXValue": value,
                       "AXFrame": [10, 10, 120, 20]}
    return nodes


def test_a_pop_up_shows_the_option_it_holds_to_the_planner() -> None:
    snap = read(pop_up("PDF"))
    option = snap.get(1)

    assert option.line(values=True) == '#1 popup "Format" = "PDF" pick'
    assert option.line() == '#1 popup "Format"'                    # the selector form stays as it was
    assert '#1 popup "Format" = "PDF" pick' in snap.serialize(values=True)
    assert " pick" not in snap.serialize()


def test_a_pop_up_with_no_option_yet_is_not_marked_pick() -> None:
    snap = read(pop_up())
    option = snap.get(1)

    assert option.line(values=True) == '#1 popup "Format"'
    assert " pick" not in snap.serialize(values=True)


def test_a_menu_button_shows_the_option_it_holds_to_the_planner() -> None:
    nodes = window(["actions"])
    nodes["actions"] = {"AXRole": "AXMenuButton", "AXTitle": "Actions", "AXValue": "Action 3",
                        "AXFrame": [10, 10, 120, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 menubutton "Actions" = "Action 3" pick'


def test_a_combobox_shows_the_option_it_holds_without_the_pick_marker() -> None:
    nodes = window(["fruit"])
    nodes["fruit"] = {"AXRole": "AXComboBox", "AXTitle": "Fruit", "AXValue": "Huckleberry",
                      "AXFrame": [10, 10, 120, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 combobox "Fruit" = "Huckleberry"'


def test_a_slider_still_shows_its_number_and_is_not_marked_pick() -> None:
    nodes = window(["red"])
    nodes["red"] = {"AXRole": "AXSlider", "AXTitle": "Red", "AXValue": 200, "AXFrame": [10, 10, 200, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 slider "Red" = "200"'


def test_a_date_field_shows_the_date_it_holds_and_is_not_a_pick_list() -> None:
    nodes = window(["date"])
    nodes["date"] = {"AXRole": "AXDateField", "AXTitle": "Date", "AXValue": "3/15/2027",
                     "AXFrame": [10, 10, 200, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 datefield "Date" = "3/15/2027"'


def test_a_cloud_brain_is_never_given_the_chosen_option_or_the_pick_marker() -> None:
    snap = read(pop_up("PDF"))
    private = snap.serialize(private=True, values=True)

    assert "PDF" not in private and " pick" not in private
    assert '#1 popup "Format" = "PDF" pick' in snap.serialize(values=True)


def test_a_table_row_and_its_cells_reach_the_planner_with_the_selection() -> None:
    nodes = window(["files"])
    nodes["files"] = {"AXRole": "AXTable", "AXTitle": "Files", "AXFrame": [0, 0, 600, 300],
                      "AXChildren": ["row"]}
    nodes["row"] = {"AXRole": "AXRow", "AXTitle": "beta.txt", "AXSelected": True, "AXFrame": [0, 0, 600, 20],
                    "AXChildren": ["name", "size"]}
    nodes["name"] = {"AXRole": "AXCell", "AXTitle": "beta.txt", "AXFrame": [0, 0, 300, 20]}
    nodes["size"] = {"AXRole": "AXCell", "AXTitle": "11 bytes", "AXFrame": [300, 0, 300, 20]}

    text = read(nodes).serialize(values=True)

    assert '#1 table "Files"' in text
    assert 'row "beta.txt" selected' in text
    assert 'cell "11 bytes"' in text


@pytest.mark.parametrize("intent", ["find", "bold", "italic", "underline", "save"])
def test_the_rich_text_and_save_plans_are_one_bounded_line_each(intent: str) -> None:
    line, = controls.plan(intent)
    action = parse_line(line)

    assert action is not None
    assert describe.description(action, "en", "Send") is not None


def test_a_pick_list_with_no_option_yet_makes_the_screen_observable() -> None:
    screen = Screen.read(read(pop_up()), None)

    assert widget.is_stateful("popup")
    assert screen.observable


def test_a_window_of_plain_buttons_is_not_reported_as_observable() -> None:
    nodes = window(["add"])
    nodes["add"] = {"AXRole": "AXButton", "AXTitle": "Add", "AXFrame": [10, 10, 60, 20]}

    assert not Screen.read(read(nodes), None).observable


def test_a_changed_option_is_reported_without_copying_the_option() -> None:
    before = Screen.read(read(pop_up("PDF")), None)
    after = Screen.read(read(pop_up("DOCX")), None)

    change = before.change(after)

    assert change == "Controls or their state changed. Inspect the latest controls."
    assert "PDF" not in change and "DOCX" not in change
