from __future__ import annotations

import pytest

from runtime.axtree import Element
from runtime.scroll_target import compute_scroll_zone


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
