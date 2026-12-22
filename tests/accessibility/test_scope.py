"""Only what is on top of a window is read: a sheet, or an open context menu. Fakes only."""
import pytest

import tests.support.axfakes as F
from runtime import axtree, scope
from runtime.axtree import Element, Snapshot
from runtime.ready import has_content, wait_page
from runtime.session import should_read_pixels
from vendor.opendive.mac.walk import Limits

PAGE_CONTROLS = ("close", "minimize", "zoom", "toolbar", "scroll")


@pytest.fixture(autouse=True)
def no_menu_is_open():
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


def read(nodes, menus=False, broken=frozenset()):
    ax = F.CountingAX(nodes, broken=broken)
    return axtree.capture(F.FakeReader(ax), menus=menus), ax


def labels(snap):
    return {element.label for element in snap.elements}


def test_a_sheet_on_the_window_is_all_that_is_read():
    snap, _ = read(F.with_sheet(F.heavy_page()))

    assert len(snap.elements) == 12 and snap.scope == scope.SHEET and snap.dialog == "sheet"
    assert snap.window == "A heavy page"


def test_nothing_under_a_sheet_gets_an_id():
    snap, _ = read(F.with_sheet(F.heavy_page()))

    assert not labels(snap) & {"Result 0", "close", "back"}
    assert [element.id for element in snap.elements] == list(range(1, 13))


def test_knowing_what_is_on_top_costs_no_extra_call():
    snap, ax = read(F.heavy_page())

    assert len(snap.elements) == 546 and snap.scope == ""
    assert [ax.calls_for(child) for child in PAGE_CONTROLS] == [1, 1, 1, 1, 1]


def test_under_a_sheet_the_page_is_never_asked_anything():
    _, ax = read(F.with_sheet(F.heavy_page()))

    assert ax.calls_for("web") == 0 and ax.calls_for("link 0") == 0
    assert ax.calls_for("sheet") == 1


def test_a_window_with_two_sheets_is_read_whole():
    nodes = F.with_sheet(F.heavy_page())
    nodes["window"]["AXChildren"].append("second sheet")
    nodes["second sheet"] = {"AXRole": "AXSheet", "AXFrame": [300, 50, 600, 400], "AXChildren": []}

    snap, _ = read(nodes)

    assert len(snap.elements) == 558 and snap.scope == ""


def test_a_child_of_the_window_that_cannot_be_read_means_the_whole_window_is_read():
    snap, _ = read(F.with_sheet(F.heavy_page()), broken=frozenset({"close"}))

    assert "Result 0" in labels(snap) and "Choice 0" in labels(snap) and snap.scope == ""


@pytest.mark.parametrize("role", ["AXPopover", "AXDrawer", "AXGroup"])
def test_a_surface_that_leaves_the_window_usable_is_read_with_the_window(role):
    snap, _ = read(F.with_sheet(F.heavy_page(), role=role))

    assert "Result 0" in labels(snap) and "Choice 0" in labels(snap) and snap.scope == ""


def test_a_dialog_of_the_page_itself_is_read_with_the_page():
    nodes = F.with_sheet(F.heavy_page(), role="AXGroup", subrole="AXApplicationDialog", parent="web")

    snap, _ = read(nodes)

    assert "Result 0" in labels(snap) and "Choice 0" in labels(snap) and snap.scope == ""


def test_an_alert_window_in_front_is_the_only_window_read():
    snap, ax = read(F.with_alert_in_front(F.heavy_page()))

    assert labels(snap) == {"don't save", "cancel", "save"} and snap.dialog == "dialog"
    assert ax.calls_for("web") == 0


def test_an_open_context_menu_is_all_that_is_read():
    axtree.note_context_menu(F.MENU_OWNER)

    snap, ax = read(F.with_context_menu(F.heavy_page()))

    assert [element.kind for element in snap.elements] == ["menuitem"] * F.MENU_ITEMS
    assert snap.scope == scope.CONTEXT_MENU and snap.context_menu and snap.window == "A heavy page"
    assert ax.calls_for("web") == 0


@pytest.mark.parametrize(("of_the_app_in_front", "is_read"), [(True, True), (False, False)])
def test_a_menu_left_open_in_another_app_does_not_cover_the_one_in_front(of_the_app_in_front, is_read):
    axtree.note_context_menu(F.MENU_OWNER, pid=F.APP["pid"] if of_the_app_in_front else 77)

    snap, _ = read(F.with_context_menu(F.heavy_page()))

    assert snap.context_menu is is_read and ("Result 0" in labels(snap)) is not is_read
    assert axtree.is_context_menu_noted()


def test_a_palette_in_the_menu_a_page_draws_is_read_with_its_items():
    nodes = F.with_context_menu(F.heavy_page())
    nodes["context menu"]["AXChildren"] = ["yellow", *nodes["context menu"]["AXChildren"]]
    nodes["yellow"] = {"AXRole": "AXCheckBox", "AXDescription": "yellow", "AXFrame": [10, 10, 20, 20]}
    axtree.note_context_menu(F.MENU_OWNER)

    snap, _ = read(nodes)

    assert [element.label for element in snap.elements if element.kind != "menuitem"] == ["yellow"]
    assert [element.id for element in snap.elements] == list(range(1, len(snap.elements) + 1))


def test_an_app_with_an_open_menu_is_not_asked_what_has_the_keyboard():
    axtree.note_context_menu(F.MENU_OWNER)

    snap, ax = read(F.with_context_menu(F.heavy_page()))

    assert snap.context_menu and not any("AXFocusedUIElement" in names for _, names in ax.asked)


def test_the_menu_bar_is_not_read_under_an_open_context_menu():
    axtree.forget_menus()
    axtree.note_context_menu(F.MENU_OWNER)

    snap, ax = read(F.with_menu_bar(F.with_context_menu(F.heavy_page())), menus=True)

    assert all(element.kind == "menuitem" for element in snap.elements)
    assert ax.calls_for("menu bar") == 0


def test_a_context_menu_that_closed_means_the_whole_window_again():
    axtree.note_context_menu(F.MENU_OWNER)

    snap, _ = read(F.heavy_page())

    assert len(snap.elements) == 546 and snap.scope == "" and not axtree.is_context_menu_noted()


def test_the_one_sheet_among_the_children_of_a_window_is_on_top():
    assert scope.surface_on_top(["AXButton", "AXToolbar", "AXSheet"]) == 2
    assert scope.surface_on_top(["AXButton", "AXPopover"]) is None
    assert scope.surface_on_top(["AXSheet", "AXSheet"]) is None
    assert scope.surface_on_top([None, "AXSheet"]) is None
    assert scope.surface_on_top([]) is None


def sheet_read(elements=2):
    return Snapshot(app={"name": "Safari", "pid": 41}, window="w", scope=scope.SHEET, dialog="sheet",
                    elements=[Element(i + 1, "AXButton", "button", f"b{i}") for i in range(elements)])


def test_a_page_with_a_sheet_on_top_has_something_to_act_on():
    assert has_content(sheet_read(), min_web=3)
    assert not has_content(Snapshot(app={}), min_web=3)


def test_waiting_for_a_page_ends_when_a_sheet_is_on_top_of_it():
    result = wait_page(object(), lambda reader: sheet_read(), timeout_s=5.0, min_web=3, sleep=lambda seconds: None)

    assert result["stable"] and result["samples"] == 2


def test_the_pixels_of_a_window_under_a_sheet_are_not_read():
    assert not should_read_pixels(sheet_read(elements=2), look=False, dry_run=False)
    assert should_read_pixels(Snapshot(app={}, elements=[]), look=False, dry_run=False)
    assert should_read_pixels(sheet_read(elements=2), look=True, dry_run=False)


class StalledAX(F.CountingAX):
    """An app that answers for its window and then for nothing else: each question takes its whole timeout."""

    TIMEOUT_IN_SECONDS = 1.0

    def __init__(self, nodes):
        super().__init__(nodes)
        self.time = 0.0

    def attrs(self, element, names):
        if element == "window":
            return super().attrs(element, names)
        self.time += self.TIMEOUT_IN_SECONDS
        return {}


def test_an_app_that_stops_answering_does_not_hold_the_read_past_its_budget():
    nodes = F.heavy_page()
    nodes["window"]["AXChildren"] = [f"control {index}" for index in range(40)]
    ax = StalledAX(nodes)
    limits = Limits(max_nodes=1500, budget_s=1.5)

    tree, stats = axtree._walk_window(ax, "window", limits, clock=lambda: ax.time)

    assert ax.time <= limits.budget_s + ax.TIMEOUT_IN_SECONDS
    assert stats["truncated"] == "time" and tree["title"] == "A heavy page"
