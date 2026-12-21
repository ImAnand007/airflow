from __future__ import annotations

import pytest

from runtime import axtree, controlaction
from tests.support.axfakes import FakeReader

PARENT_READ_CAP = 64


class Handle:
    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)

    def __repr__(self) -> str:
        return f"Handle({self.name})"


class FocusAX:
    def __init__(self, nodes: dict, focused: object | None) -> None:
        self.nodes = nodes
        self.focused = focused
        self.app = Handle("app")
        self.parent_reads = 0

    def app_element(self, pid: int) -> object:
        return self.app

    def attr_raw(self, element: object, name: str) -> object:
        if element == self.app and name == "AXFocusedUIElement":
            return self.focused
        if name == "AXParent":
            if self.parent_reads >= PARENT_READ_CAP:
                return None
            self.parent_reads += 1
        return self.nodes.get(element, {}).get(name)

    def attr(self, element: object, name: str) -> object:
        return self.nodes.get(element, {}).get(name)

    def attrs(self, element: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(element, {})
        return {name: node.get(name) for name in names}

    def set_attr(self, element: object, name: str, value: object) -> int:
        return 0


@pytest.fixture(autouse=True)
def no_open_menu():
    axtree.forget_context_menu()
    axtree.forget_menus()
    yield
    axtree.forget_context_menu()


def tree(focused: object | None, reports_focused: bool = True) -> FocusAX:
    app, window, search = Handle("app"), Handle("window"), Handle("search")
    row, cell, text = Handle("row"), Handle("cell"), Handle("text")
    nodes = {
        app: {"AXFocusedWindow": window, "AXMainWindow": window, "AXFocusedUIElement": focused},
        window: {"AXRole": "AXWindow", "AXTitle": "Lista", "AXChildren": [search, row]},
        search: {"AXRole": "AXTextField", "AXTitle": "Buscar", "AXParent": window, "AXFrame": [10, 10, 200, 20]},
        row: {"AXRole": "AXRow", "AXChildren": [cell], "AXParent": window, "AXFocused": reports_focused,
              "AXFrame": [10, 40, 200, 20]},
        cell: {"AXRole": "AXCell", "AXChildren": [text], "AXParent": row, "AXFocused": reports_focused},
        text: {"AXRole": "AXStaticText", "AXValue": "documento.txt", "AXParent": cell},
    }
    return FocusAX(nodes, focused)


def read(backend: FocusAX):
    return axtree.capture(FakeReader(backend), menus=False)


def focused_elements(snap):
    return [element for element in snap.elements if element.focused]


def test_the_element_the_app_says_is_focused_is_the_only_one_marked():
    snap = read(tree(Handle("search")))

    marked = focused_elements(snap)

    assert len(marked) == 1 and marked[0].label == "Buscar"


def test_a_row_that_reports_focused_does_not_pass_for_the_keyboard():
    snap = read(tree(Handle("search")))

    row = next(element for element in snap.elements if element.kind == "row")

    assert not row.focused


def test_a_focused_element_below_the_tree_marks_its_nearest_ancestor():
    snap = read(tree(Handle("text"), reports_focused=False))

    marked = focused_elements(snap)

    assert len(marked) == 1 and marked[0].kind == "row"


def test_a_focused_element_outside_the_read_marks_nothing():
    snap = read(tree(Handle("somewhere else")))

    assert focused_elements(snap) == []


def test_the_per_node_flags_stand_when_the_app_names_no_focused_element():
    snap = read(tree(None))

    assert {element.kind for element in focused_elements(snap)} == {"row"}


def test_a_parent_chain_that_loops_is_walked_only_a_bounded_number_of_times():
    backend = tree(Handle("loop"))
    backend.nodes[Handle("loop")] = {"AXRole": "AXRow", "AXParent": Handle("loop")}

    snap = read(backend)

    assert focused_elements(snap) == []
    assert backend.parent_reads <= controlaction.FOCUS_ANCESTOR_LIMIT


def capture_with_editor(node: dict):
    backend = tree(Handle("editor"))
    backend.nodes[Handle("editor")] = node

    return read(backend)


def test_a_field_with_the_keyboard_that_the_window_does_not_list_is_read_too():
    snapshot = capture_with_editor({"AXRole": "AXTextField", "AXValue": "alpha", "AXFrame": [5, 5, 80, 18]})
    focused = [element for element in snapshot.elements if element.focused]

    assert [(element.kind, element.value, element.frame) for element in focused] == [("textfield", "alpha", [5, 5, 80, 18])]
    assert [element.id for element in snapshot.elements] == list(range(1, len(snapshot.elements) + 1))


def test_the_contents_of_an_unlisted_secure_field_are_never_read():
    node = {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXValue": "hunter2"}
    focused = next(element for element in capture_with_editor(node).elements if element.focused)

    assert focused.secure and focused.kind == "securefield" and focused.value == ""


def test_an_unlisted_control_that_takes_no_text_is_left_out():
    assert not [element for element in capture_with_editor({"AXRole": "AXGroup"}).elements if element.focused]
