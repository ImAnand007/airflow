from __future__ import annotations

import pytest

import tests.support.axfakes as F
from runtime import axtree, controls, describe
from runtime.actions import parse_line


Nodes = dict[str, dict[str, object]]


def read(nodes: Nodes) -> axtree.Snapshot:
    """Capture the fake window through the vendored reader."""
    return axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=False)


def window(children: list[str]) -> Nodes:
    """Build a fake Finder window."""
    return {"app": {"AXFocusedWindow": "win", "AXMenuBar": None},
            "win": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Finder",
                    "AXFrame": [0, 0, 900, 600], "AXChildren": list(children)}}


def test_the_reader_reads_the_role_kinds_the_controls_module_names() -> None:
    assert axtree.ACTIONABLE is controls.ACTIONABLE


def test_every_named_kind_has_its_roles() -> None:
    assert controls.short_kind("AXMenuItem") == "menu"
    assert controls.short_kind("AXTab") == "tab"
    assert controls.short_kind("AXTable") == "table"
    assert controls.short_kind("AXOutline") == "outline"
    assert controls.short_kind("AXList") == "list"
    assert controls.short_kind("AXColumn") == "column"
    assert controls.short_kind("AXImage") == "icon"
    assert controls.short_kind("AXIcon") == "icon"
    assert controls.short_kind("AXSlider") == "slider"
    assert controls.short_kind("AXDateTimeArea") == "datefield"


def test_a_search_subrole_wins_over_its_role() -> None:
    assert controls.short_kind("AXTextField", "AXSearchField") == "searchfield"
    assert controls.short_kind("AXSearchField", "") == "searchfield"
    assert controls.short_kind("AXUnknown", "") is None


def test_a_selection_reported_as_a_number_or_its_string_counts() -> None:
    assert controls.reports_selected(True) and controls.reports_selected(1) and controls.reports_selected("1")
    assert not controls.reports_selected(False) and not controls.reports_selected(0)
    assert not controls.reports_selected(None) and not controls.reports_selected("0")


def test_a_finder_icon_view_item_is_read_as_an_icon_that_can_be_named() -> None:
    nodes = window(["icon"])
    nodes["icon"] = {"AXRole": "AXImage", "AXTitle": "informe.pdf", "AXFrame": [20, 60, 80, 90]}

    snap = read(nodes)

    assert [(element.id, element.kind, element.label) for element in snap.elements] == [(1, "icon", "informe.pdf")]
    assert snap.serialize() == 'app "Safari" window "Finder"\n#1 icon "informe.pdf"'


def test_a_cloud_brain_is_never_given_a_file_name_from_an_icon_view() -> None:
    nodes = window(["icon"])
    nodes["icon"] = {"AXRole": "AXImage", "AXTitle": "informe confidencial.pdf", "AXFrame": [20, 60, 80, 90]}

    snap = read(nodes)
    private = snap.serialize(private=True)

    assert "#1 icon" in private and "informe confidencial.pdf" not in private
    assert "informe confidencial.pdf" in snap.serialize()


def test_a_picture_inside_a_page_is_its_content_and_not_a_control() -> None:
    nodes = window(["scroll"])
    nodes["scroll"] = {"AXRole": "AXScrollArea", "AXFrame": [0, 0, 900, 600], "AXChildren": ["web"]}
    nodes["web"] = {"AXRole": "AXWebArea", "AXURL": "https://example.org/", "AXFrame": [0, 0, 900, 600],
                    "AXChildren": ["pic"]}
    nodes["pic"] = {"AXRole": "AXImage", "AXTitle": "logo", "AXFrame": [10, 10, 100, 60]}

    snap = read(nodes)

    assert snap.elements == []
    assert controls.kind_for("AXImage", "", in_web=False) == "icon"
    assert controls.kind_for("AXImage", "", in_web=True) is None


def test_the_selected_row_of_a_list_is_marked_for_the_planner() -> None:
    nodes = window(["outline"])
    nodes["outline"] = {"AXRole": "AXOutline", "AXTitle": "Documents", "AXFrame": [0, 0, 600, 300],
                        "AXChildren": ["r1", "r2"]}
    nodes["r1"] = {"AXRole": "AXRow", "AXTitle": "a.txt", "AXSelected": True, "AXFrame": [0, 0, 600, 20]}
    nodes["r2"] = {"AXRole": "AXRow", "AXTitle": "b.txt", "AXFrame": [0, 30, 600, 20]}

    snap = read(nodes)

    assert [(element.kind, element.label) for element in snap.elements] == \
        [("outline", "Documents"), ("row", "a.txt"), ("row", "b.txt")]
    assert snap.get(2).selected and snap.get(2).line(values=True) == '#2 row "a.txt" selected'
    assert not snap.get(3).selected


def test_the_tab_that_is_showing_is_marked_for_the_planner_and_not_for_the_selector() -> None:
    nodes = window(["tabs"])
    nodes["tabs"] = {"AXRole": "AXTabGroup", "AXFrame": [0, 0, 900, 40], "AXChildren": ["tab a", "tab b"]}
    nodes["tab a"] = {"AXRole": "AXTab", "AXTitle": "Carl Andersen", "AXSelected": 1, "AXFrame": [10, 0, 120, 30]}
    nodes["tab b"] = {"AXRole": "AXTab", "AXTitle": "Alfred", "AXFrame": [140, 0, 120, 30]}

    snap = read(nodes)

    selected, other = snap.get(1), snap.get(2)
    assert (selected.kind, selected.label, selected.selected) == ("tab", "Carl Andersen", True)
    assert selected.line(values=True) == '#1 tab "Carl Andersen" selected'
    assert selected.line() == '#1 tab "Carl Andersen"'          # the trained form stays as it was
    assert not other.selected and other.line(values=True) == '#2 tab "Alfred"'


def test_a_slider_and_a_stepper_show_their_number_to_the_planner() -> None:
    nodes = window(["slider", "stepper"])
    nodes["slider"] = {"AXRole": "AXSlider", "AXTitle": "Red", "AXValue": 200, "AXFrame": [10, 10, 200, 20]}
    nodes["stepper"] = {"AXRole": "AXIncrementor", "AXTitle": "Count", "AXValue": 3.0, "AXFrame": [10, 40, 40, 20]}

    snap = read(nodes)
    lines = {element.label: element.line(values=True) for element in snap.elements}

    assert lines["Red"] == '#1 slider "Red" = "200"'
    assert lines["Count"] == '#2 stepper "Count" = "3"'
    assert snap.get(1).line() == '#1 slider "Red"'              # the selector is not shown the value


def test_a_date_control_shows_the_date_it_holds() -> None:
    nodes = window(["date", "area"])
    nodes["date"] = {"AXRole": "AXDateField", "AXTitle": "Date", "AXValue": "3/15/2027",
                     "AXFrame": [10, 10, 200, 20]}
    nodes["area"] = {"AXRole": "AXDateTimeArea", "AXTitle": "When", "AXValue": "20 March 2027",
                     "AXFrame": [10, 40, 200, 20]}

    snap = read(nodes)

    assert snap.get(1).kind == "datefield"
    assert snap.get(1).line(values=True) == '#1 datefield "Date" = "3/15/2027"'
    assert snap.get(2).line(values=True) == '#2 datefield "When" = "20 March 2027"'


def test_a_table_and_a_column_header_are_read_so_the_list_can_be_worked() -> None:
    nodes = window(["table"])
    nodes["table"] = {"AXRole": "AXTable", "AXTitle": "Files", "AXFrame": [0, 0, 600, 300],
                      "AXChildren": ["column"]}
    nodes["column"] = {"AXRole": "AXColumn", "AXTitle": "Size", "AXFrame": [300, 0, 100, 20]}

    snap = read(nodes)

    assert [(element.kind, element.label) for element in snap.elements] == \
        [("table", "Files"), ("column", "Size")]


def test_a_cell_that_repeats_its_row_is_not_listed_twice_but_two_rows_stay() -> None:
    nodes = window(["table"])
    nodes["table"] = {"AXRole": "AXTable", "AXFrame": [0, 0, 600, 300], "AXChildren": ["r1", "r2"]}
    nodes["r1"] = {"AXRole": "AXRow", "AXFrame": [0, 0, 600, 20], "AXChildren": ["c1"]}
    nodes["c1"] = {"AXRole": "AXCell", "AXTitle": "nota.txt", "AXFrame": [0, 0, 300, 20]}
    nodes["r2"] = {"AXRole": "AXRow", "AXFrame": [0, 30, 600, 20], "AXChildren": ["c2"]}
    nodes["c2"] = {"AXRole": "AXCell", "AXTitle": "nota.txt", "AXFrame": [0, 30, 300, 20]}

    snap = read(nodes)

    assert [(element.id, element.kind, element.label) for element in snap.elements] == \
        [(1, "row", "nota.txt"), (2, "row", "nota.txt")]
    assert snap.serialize().count('row "nota.txt"') == 2


def test_two_controls_that_share_a_label_are_both_kept_as_distinct_targets() -> None:
    nodes = window(["b1", "b2"])
    nodes["b1"] = {"AXRole": "AXButton", "AXTitle": "Add", "AXFrame": [10, 10, 60, 20]}
    nodes["b2"] = {"AXRole": "AXButton", "AXTitle": "Add", "AXFrame": [10, 40, 60, 20]}

    snap = read(nodes)

    assert [(element.id, element.kind, element.label) for element in snap.elements] == \
        [(1, "button", "Add"), (2, "button", "Add")]


def test_a_secure_field_is_listed_but_its_contents_are_never_read() -> None:
    nodes = window(["password"])
    nodes["password"] = {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password",
                         "AXValue": "hunter2", "AXFrame": [10, 10, 200, 20]}

    snap = read(nodes)
    field = snap.get(1)

    assert (field.kind, field.secure, field.value) == ("securefield", True, "")
    assert field.line(values=True) == '#1 securefield "Password"'
    assert "hunter2" not in snap.serialize()


@pytest.mark.parametrize("intent", ["select_all", "select_text", "replace_selection", "find", "bold", "italic",
                                    "underline", "save"])
def test_every_bounded_keyboard_plan_is_an_action_line_the_executor_already_runs(intent: str) -> None:
    line, = controls.plan(intent, text="sample")
    action = parse_line(line)

    assert action is not None
    assert describe.description(action, "en", "Send") is not None


def test_a_plan_that_is_not_known_has_nothing() -> None:
    assert controls.plan("nothing-at-all") == ()


@pytest.mark.parametrize("role", ["AXColumn", "AXTable", "AXOutline", "AXList", "AXBrowser", "AXGrid"])
def test_private_snapshots_omit_collection_names(role: str) -> None:
    nodes = window(["collection"])
    nodes["collection"] = {"AXRole": role, "AXTitle": "Private project", "AXFrame": [0, 0, 300, 200]}

    snapshot = read(nodes)

    assert "Private project" in snapshot.serialize()
    assert snapshot.serialize(private=True, values=True).splitlines()[1] == f"#1 {controls.short_kind(role)}"


def test_a_column_never_inherits_secure_contents_or_exports_descendant_text() -> None:
    tree = {"role": "AXColumn", "children": [
        {"role": "AXTextField", "subrole": "AXSecureTextField", "value": "hidden sample"},
        {"role": "AXTextField", "value": "local sample"},
    ]}
    snapshot = axtree.Snapshot(app={}, elements=axtree._window_read(tree, 0).elements)

    assert snapshot.elements[0].label == "local sample"
    assert "hidden sample" not in snapshot.serialize(values=True)
    assert "local sample" not in snapshot.serialize(private=True)


@pytest.mark.parametrize("intent", ["select_text", "replace_selection"])
def test_text_actions_round_trip_literal_quotes_and_backslashes(intent: str) -> None:
    text = 'a "quoted" \\path\\'
    line, = controls.plan(intent, text)
    action = parse_line(line)

    assert action is not None and action.text == text


@pytest.mark.parametrize("text", ["", "first\nkey cmd+s", "first\r", "a\u2028b"])
def test_text_plans_refuse_missing_or_multiline_arguments(text: str) -> None:
    assert controls.plan("select_text", text) == ()
    assert controls.plan("replace_selection", text) == ()


def test_cell_deduplication_uses_the_actual_row_even_across_a_button() -> None:
    nodes = window(["row", "other", "unrelated"])
    nodes["row"] = {"AXRole": "AXRow", "AXTitle": "File", "AXChildren": ["button", "cell"]}
    nodes["button"] = {"AXRole": "AXButton", "AXTitle": "Expand"}
    nodes["cell"] = {"AXRole": "AXCell", "AXTitle": "File"}
    nodes["other"] = {"AXRole": "AXRow", "AXTitle": "File"}
    nodes["unrelated"] = {"AXRole": "AXCell", "AXTitle": "File"}

    snapshot = read(nodes)

    assert [element.handle for element in snapshot.elements] == ["row", "button", "other", "unrelated"]


@pytest.mark.parametrize("role", ["AXSlider", "AXIncrementor"])
def test_planner_can_observe_small_adjustments(role: str) -> None:
    nodes = window(["control"])
    nodes["control"] = {"AXRole": role, "AXTitle": "Gain", "AXValue": 0.004}

    assert '"Gain" = "0.004"' in read(nodes).serialize(values=True)


def test_finder_icon_selection_is_visible_to_the_planner() -> None:
    nodes = window(["list"])
    nodes["list"] = {"AXRole": "AXList", "AXVisibleChildren": ["icon"]}
    nodes["icon"] = {"AXRole": "AXImage", "AXTitle": "File", "AXSelected": "1"}

    assert '#1 icon "File" selected' in read(nodes).serialize(values=True)


def test_context_menu_keeps_distinct_handles_with_the_same_title() -> None:
    nodes = window([])
    nodes["owner"] = {"AXChildren": ["menu"]}
    nodes["menu"] = {"AXRole": "AXMenu", "AXChildren": ["first", "second"]}
    nodes["first"] = {"AXRole": "AXMenuItem", "AXTitle": "Open"}
    nodes["second"] = {"AXRole": "AXMenuItem", "AXTitle": "Open", "AXMenuItemMarkChar": "✓"}

    axtree.note_context_menu("owner")
    try:
        snapshot = read(nodes)
    finally:
        axtree.forget_context_menu()

    assert [(element.handle, element.marked) for element in snapshot.elements] == [("first", False), ("second", True)]


def test_distinct_columns_with_the_same_text_keep_their_cell_targets() -> None:
    nodes = window(["row"])
    nodes["row"] = {"AXRole": "AXRow", "AXTitle": "Sample", "AXChildren": ["left", "right"]}
    nodes["left"] = {"AXRole": "AXCell", "AXTitle": "Sample", "AXFrame": [0, 0, 50, 20]}
    nodes["right"] = {"AXRole": "AXCell", "AXTitle": "Sample", "AXFrame": [50, 0, 50, 20]}

    assert [element.handle for element in read(nodes).elements] == ["row", "left", "right"]
