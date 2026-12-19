from __future__ import annotations

from vendor.opendive.mac import tree as T

import tests.support.axfakes as F
from runtime import axtree, controls, widget, widgetstate


Nodes = dict[str, dict[str, object]]


def read(nodes: Nodes) -> axtree.Snapshot:
    """Capture the fake window through the vendored reader."""
    return axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=False)


def window(children: list[str]) -> Nodes:
    """Build a fake Finder window."""
    return {"app": {"AXFocusedWindow": "win", "AXMenuBar": None},
            "win": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Finder",
                    "AXFrame": [0, 0, 900, 600], "AXChildren": list(children)}}


def test_a_control_disabled_as_the_number_zero_is_read_as_taking_no_input() -> None:
    assert controls.reports_enabled(None) is True
    assert controls.reports_enabled(True) is True and controls.reports_enabled(1) is True
    assert controls.reports_enabled("true") is True
    assert controls.reports_enabled(False) is False and controls.reports_enabled(0) is False
    assert controls.reports_enabled("0") is False and controls.reports_enabled("false") is False


def test_a_button_disabled_as_the_number_zero_is_shown_disabled() -> None:
    nodes = window(["add"])
    nodes["add"] = {"AXRole": "AXButton", "AXTitle": "Add", "AXEnabled": 0, "AXFrame": [10, 10, 60, 20]}

    snap = read(nodes)

    assert snap.get(1).enabled is False
    assert snap.get(1).line(values=True) == '#1 button "Add" disabled'


def test_a_disabled_item_of_a_context_menu_is_shown_disabled() -> None:
    nodes = window([])
    nodes["owner"] = {"AXChildren": ["menu"]}
    nodes["menu"] = {"AXRole": "AXMenu", "AXChildren": ["first", "second"]}
    nodes["first"] = {"AXRole": "AXMenuItem", "AXTitle": "Paste", "AXEnabled": 0}
    nodes["second"] = {"AXRole": "AXMenuItem", "AXTitle": "Copy", "AXEnabled": True}

    axtree.note_context_menu("owner")
    try:
        snap = read(nodes)
    finally:
        axtree.forget_context_menu()

    assert snap.get(1).line() == '#1 menuitem "Paste" disabled'
    assert snap.get(2).enabled and snap.get(2).line() == '#2 menuitem "Copy"'


def test_a_disabled_item_of_the_menu_bar_is_shown_disabled() -> None:
    nodes = window([])
    nodes["app"]["AXMenuBar"] = "menu bar"
    nodes["menu bar"] = {"AXRole": "AXMenuBar", "AXChildren": ["file"]}
    nodes["file"] = {"AXRole": "AXMenuBarItem", "AXTitle": "File", "AXChildren": ["file menu"]}
    nodes["file menu"] = {"AXRole": "AXMenu", "AXChildren": ["new window"]}
    nodes["new window"] = {"AXRole": "AXMenuItem", "AXTitle": "New Window", "AXEnabled": 0,
                           "AXMenuItemCmdChar": "N", "AXMenuItemCmdModifiers": 0}

    axtree.forget_menus()
    snap = axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=True)
    item = next(element for element in snap.elements if element.kind == "menu")

    assert item.enabled is False
    assert item.line().endswith("disabled")


def test_a_tab_group_names_its_showing_tab_through_selected_children() -> None:
    nodes = window(["tabs"])
    nodes["tabs"] = {"AXRole": "AXTabGroup", "AXFrame": [0, 0, 900, 40],
                     "AXSelectedChildren": ["tab b"], "AXChildren": ["tab a", "tab b"]}
    nodes["tab a"] = {"AXRole": "AXTab", "AXTitle": "Carl Andersen", "AXFrame": [10, 0, 120, 30]}
    nodes["tab b"] = {"AXRole": "AXTab", "AXTitle": "Alfred", "AXFrame": [140, 0, 120, 30]}

    snap = read(nodes)

    assert snap.get(2).line(values=True) == '#2 tab "Alfred" selected'
    assert snap.get(1).line(values=True) == '#1 tab "Carl Andersen"'


def test_a_radio_group_names_its_chosen_option_through_selected_children() -> None:
    nodes = window(["group"])
    nodes["group"] = {"AXRole": "AXRadioGroup", "AXFrame": [0, 0, 300, 80],
                      "AXSelectedChildren": ["opt b"], "AXChildren": ["opt a", "opt b"]}
    nodes["opt a"] = {"AXRole": "AXRadioButton", "AXTitle": "Small", "AXFrame": [10, 10, 100, 20]}
    nodes["opt b"] = {"AXRole": "AXRadioButton", "AXTitle": "Large", "AXFrame": [10, 40, 100, 20]}

    snap = read(nodes)

    assert snap.get(2).line(values=True) == '#2 radio "Large" selected'
    assert snap.get(1).line(values=True) == '#1 radio "Small"'


def test_a_list_names_its_selected_row_through_selected_children() -> None:
    nodes = window(["outline"])
    nodes["outline"] = {"AXRole": "AXOutline", "AXTitle": "Documents", "AXFrame": [0, 0, 600, 300],
                        "AXSelectedChildren": ["row b"], "AXChildren": ["row a", "row b"]}
    nodes["row a"] = {"AXRole": "AXRow", "AXTitle": "a.txt", "AXFrame": [0, 0, 600, 20]}
    nodes["row b"] = {"AXRole": "AXRow", "AXTitle": "b.txt", "AXFrame": [0, 30, 600, 20]}

    snap = read(nodes)

    assert snap.get(3).line(values=True) == '#3 row "b.txt" selected'
    assert snap.get(2).line(values=True) == '#2 row "a.txt"'


def test_selected_children_that_were_not_read_mark_nothing() -> None:
    nodes = window(["tabs"])
    nodes["tabs"] = {"AXRole": "AXTabGroup", "AXFrame": [0, 0, 900, 40],
                     "AXSelectedChildren": ["an option of a menu that is not in the window"],
                     "AXChildren": ["tab a"]}
    nodes["tab a"] = {"AXRole": "AXTab", "AXTitle": "Only", "AXFrame": [10, 0, 120, 30]}

    snap = read(nodes)

    assert snap.get(1).selected is False


def test_an_announced_selection_marks_a_child_visited_after_its_container() -> None:
    announced: set[object] = set()
    group = {T.HANDLE: "group", "role": "AXTabGroup"}
    chosen = {T.HANDLE: "tab b", "role": "AXTab"}
    other = {T.HANDLE: "tab a", "role": "AXTab"}

    widgetstate.mark_announced_selection(group, {"AXSelectedChildren": ["tab b"]}, announced)
    widgetstate.mark_announced_selection(other, {}, announced)
    widgetstate.mark_announced_selection(chosen, {}, announced)

    assert announced == {"tab b"}
    assert chosen.get("selected") is True
    assert "selected" not in other and "selected" not in group


def test_a_node_whose_handle_was_not_kept_announces_nothing() -> None:
    announced: set[object] = set()
    group = {"role": "AXTabGroup"}

    widgetstate.mark_announced_selection(group, {"AXSelectedChildren": ["tab b"]}, announced)

    assert not announced and "selected" not in group


def test_a_slider_shows_the_numeric_range_it_moves_in() -> None:
    nodes = window(["red"])
    nodes["red"] = {"AXRole": "AXSlider", "AXTitle": "Red", "AXValue": 200,
                    "AXMinValue": 0, "AXMaxValue": 255, "AXFrame": [10, 10, 200, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 slider "Red" = "200" range 0..255'
    assert snap.get(1).line() == '#1 slider "Red"'


def test_a_stepper_shows_its_range_and_a_reversed_range_is_left_out() -> None:
    nodes = window(["count", "odd"])
    nodes["count"] = {"AXRole": "AXIncrementor", "AXTitle": "Count", "AXValue": 3,
                      "AXMinValue": 1, "AXMaxValue": 12, "AXFrame": [10, 10, 40, 20]}
    nodes["odd"] = {"AXRole": "AXSlider", "AXTitle": "Odd", "AXValue": 5,
                    "AXMinValue": 9, "AXMaxValue": 1, "AXFrame": [10, 40, 40, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 stepper "Count" = "3" range 1..12'
    assert snap.get(2).line(values=True) == '#2 slider "Odd" = "5"'


def test_a_slider_without_a_declared_range_shows_only_its_number() -> None:
    nodes = window(["red"])
    nodes["red"] = {"AXRole": "AXSlider", "AXTitle": "Red", "AXValue": 0.5, "AXFrame": [10, 10, 200, 20]}

    snap = read(nodes)

    assert snap.get(1).line(values=True) == '#1 slider "Red" = "0.5"'


def test_a_range_is_only_read_for_a_numbered_control() -> None:
    assert widgetstate.value_range("AXSlider", 0, 255) == "0..255"
    assert widgetstate.value_range("AXIncrementor", 1.0, 12.0) == "1..12"
    assert widgetstate.value_range("AXSlider", None, 10) == ""
    assert widgetstate.value_range("AXSlider", 5, 5) == ""
    assert widgetstate.value_range("AXSlider", True, 10) == ""
    assert widgetstate.value_range("AXTextField", 0, 255) == ""


def test_a_tab_is_a_control_whose_state_is_watched() -> None:
    assert widget.is_stateful("tab")


def test_a_large_selection_is_indexed_without_scanning_the_entire_list() -> None:
    announced: set[object] = set()
    choices = list(range(1, 10001))
    widgetstate.mark_announced_selection({T.HANDLE: 0}, {"AXSelectedChildren": choices}, announced)
    final = {T.HANDLE: 10000}
    widgetstate.mark_announced_selection(final, {}, announced)

    assert len(announced) == len(choices)
    assert final["selected"]


def test_nonfinite_slider_bounds_are_not_sent_to_the_planner() -> None:
    assert widgetstate.value_range("AXSlider", float("nan"), 1) == ""
    assert widgetstate.value_range("AXSlider", 0, float("inf")) == ""
