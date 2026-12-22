import math

import pytest

from runtime import axtree, surface


def page(*nodes: dict) -> dict:
    return {"role": "AXWindow", "children": [{"role": "AXWebArea", "in_web": True, "children": list(nodes)}]}


def button(label: str) -> dict:
    return {"role": "AXButton", "title": label, "in_web": True, "frame": [10.0, 10.0, 30.0, 30.0]}


CANVAS = {"role": "AXImage", "in_web": True, "frame": [0.0, 120.0, 1512.0, 784.0]}


def test_a_large_picture_with_no_name_on_a_page_is_offered_first_as_a_surface():
    read = axtree._window_read(page(button("Rectangle"), button("Arrow"), CANVAS, dict(CANVAS)), max_offscreen=10)

    assert [(e.id, e.kind, e.label) for e in read.elements] == [
        (1, "canvas", "drawing surface 1512 wide 784 high"), (2, "button", "Rectangle"), (3, "button", "Arrow")]


def test_a_small_or_named_picture_is_not_a_surface():
    small = {"role": "AXImage", "in_web": True, "frame": [0.0, 0.0, 200.0, 100.0]}
    named = dict(CANVAS, description="A photo of a boat")
    outside_a_page = dict(CANVAS, in_web=False)

    read = axtree._window_read(page(button("Ok"), small, named, outside_a_page), max_offscreen=10)

    assert [e.kind for e in read.elements if e.kind == "canvas"] == []


def test_points_of_a_drag_are_counted_from_the_elements_corner_and_stay_inside_it():
    assert surface.points_inside([0.0, 120.0, 1512.0, 784.0], (300, 200), (520, 320)) == (300.0, 320.0, 520.0, 440.0)
    assert surface.points_inside([0.0, 120.0, 1512.0, 784.0], (300, 200), (1600, 320)) is None
    assert surface.points_inside([0.0, 120.0, 1512.0, 784.0], (300, 800), (400, 320)) is None


def test_a_surface_covers_another_when_it_holds_almost_all_of_it():
    assert surface.covers([0.0, 0.0, 800.0, 600.0], [0.0, 0.0, 800.0, 600.0])
    assert surface.covers([0.0, 0.0, 800.0, 600.0], [10.0, 10.0, 780.0, 580.0])
    assert not surface.covers([80.0, 80.0, 120.0, 80.0], [0.0, 0.0, 800.0, 600.0])
    assert not surface.covers([0.0, 0.0, 800.0, 400.0], [0.0, 0.0, 800.0, 600.0])
    assert not surface.covers([900.0, 0.0, 800.0, 600.0], [0.0, 0.0, 800.0, 600.0])


def test_a_large_picture_that_is_only_part_of_its_page_is_not_a_surface():
    article = {"role": "AXWindow", "children": [{"role": "AXWebArea", "in_web": True, "frame": [0.0, 120.0, 1512.0, 784.0], "children": [
        button("Subscribe"), {"role": "AXImage", "in_web": True, "frame": [200.0, 200.0, 640.0, 360.0]}]}]}
    board = {"role": "AXWindow", "children": [{"role": "AXWebArea", "in_web": True, "frame": [0.0, 120.0, 1512.0, 784.0], "children": [
        button("Rectangle"), dict(CANVAS)]}]}

    assert [e.kind for e in axtree._window_read(article, max_offscreen=10).elements] == ["button"]
    assert [e.kind for e in axtree._window_read(board, max_offscreen=10).elements] == ["canvas", "button"]


@pytest.mark.parametrize("size", [(math.inf, 800), (1200, math.inf), (math.nan, 800)])
def test_a_picture_with_no_end_is_not_a_surface(size: tuple[float, float]):
    node = {"role": "AXImage", "in_web": True, "frame": [0, 0, *size]}

    assert not surface.is_surface(node, "")
