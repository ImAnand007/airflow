from __future__ import annotations

import pytest

from runtime.axtree import Element
from runtime.scroll_target import compute_scroll_zone, scroll_zone_in_front


def web_element(frame: list[float] | None, *, in_web: bool = True,
                offscreen: bool = False) -> Element:
    return Element(id=1, role="AXLink", kind="link", label="link", frame=frame,
                   in_web=in_web, offscreen=offscreen)


def test_a_page_element_moves_the_top_edge_below_the_window_toolbar():
    area = [0.0, 0.0, 1400.0, 900.0]
    element = web_element([100.0, 70.0, 800.0, 600.0])

    assert compute_scroll_zone(area, [element]) == [0.0, 70.0, 1400.0, 830.0]


def test_the_highest_visible_page_element_sets_the_top_edge():
    area = [20.0, 30.0, 1000.0, 800.0]
    elements = [web_element([0.0, 250.0, 300.0, 400.0]), web_element([0.0, 140.0, 300.0, 400.0])]

    assert compute_scroll_zone(area, elements) == [20.0, 140.0, 1000.0, 690.0]


def test_without_page_elements_the_zone_starts_a_default_margin_below_the_top():
    area = [100.0, 50.0, 800.0, 600.0]

    assert compute_scroll_zone(area, []) == [100.0, 170.0, 800.0, 480.0]


def test_the_default_margin_never_exceeds_a_quarter_of_the_window_height():
    area = [0.0, 0.0, 800.0, 400.0]

    assert compute_scroll_zone(area, []) == [0.0, 100.0, 800.0, 300.0]


def test_hidden_and_non_page_elements_do_not_move_the_top_edge():
    area = [0.0, 0.0, 1200.0, 800.0]
    elements = [
        web_element([0.0, 100.0, 300.0, 200.0], offscreen=True),
        web_element([0.0, 110.0, 300.0, 200.0], in_web=False),
        web_element(None),
        web_element([0.0, 120.0, 0.0, 200.0]),
        web_element([0.0, 130.0, 300.0, -10.0]),
    ]

    assert compute_scroll_zone(area, elements) == [0.0, 120.0, 1200.0, 680.0]


def test_the_top_edge_never_goes_above_the_window():
    area = [0.0, 40.0, 1000.0, 600.0]
    element = web_element([0.0, 10.0, 800.0, 400.0])

    assert compute_scroll_zone(area, [element]) == [0.0, 40.0, 1000.0, 600.0]


def test_the_top_edge_never_leaves_less_than_two_fifths_of_the_window():
    area = [0.0, 40.0, 1000.0, 600.0]
    element = web_element([0.0, 500.0, 800.0, 400.0])

    assert compute_scroll_zone(area, [element]) == [0.0, 400.0, 1000.0, 240.0]


@pytest.mark.parametrize("area", [
    None,
    [],
    [0.0, 0.0, 0.0, 600.0],
    [0.0, 0.0, 800.0, 0.0],
    [0.0, 0.0, -800.0, 600.0],
    [0.0, 0.0, 800.0, -600.0],
])
def test_an_unusable_window_area_has_no_zone(area):
    assert compute_scroll_zone(area, [web_element([0.0, 50.0, 400.0, 300.0])]) is None


class Tree:
    """A window as nested nodes, which counts what is read of it."""

    AS = None

    def __init__(self, window: dict) -> None:
        self.window = window
        self.nodes_read = 0

    def app_element(self, pid: int) -> dict:
        return {"AXFocusedWindow": self.window, "AXMainWindow": self.window}

    def pid_of(self, element: object) -> int:
        return 7

    def attr_raw(self, node: dict, name: str) -> object:
        self.nodes_read += name == "AXRole"
        return node.get(name)

    def attrs(self, node: dict, names: tuple[str, ...]) -> dict:
        return {name: node[name] for name in names if name in node}


class FrontReader:
    def __init__(self, tree: Tree) -> None:
        self.ax = tree

    def actual_front(self) -> dict:
        return {"pid": 7}


def node(role: str, frame: list[float], *children: dict) -> dict:
    return {"AXRole": role, "AXFrame": frame, "AXChildren": list(children)}


def test_the_zone_in_front_starts_at_the_page_and_reads_nothing_inside_it():
    links = [node("AXLink", [0.0, 200.0 + place, 90.0, 20.0]) for place in range(250)]
    page = node("AXWebArea", [0.0, -900.0, 1000.0, 5000.0], *links)
    tree = Tree(node("AXWindow", [0.0, 30.0, 1000.0, 800.0], node("AXToolbar", [0.0, 30.0, 1000.0, 60.0]),
                     node("AXScrollArea", [0.0, 90.0, 1000.0, 740.0], page)))

    assert scroll_zone_in_front(FrontReader(tree)) == [0.0, 90.0, 1000.0, 740.0]
    assert tree.nodes_read < 10


def test_a_window_with_no_page_gets_the_default_margin():
    tree = Tree(node("AXWindow", [100.0, 50.0, 800.0, 600.0], node("AXScrollArea", [100.0, 80.0, 200.0, 570.0])))

    assert scroll_zone_in_front(FrontReader(tree)) == [100.0, 170.0, 800.0, 480.0]


def test_no_window_in_front_gives_no_zone():
    assert scroll_zone_in_front(FrontReader(Tree(None))) is None
