from __future__ import annotations

from runtime.actions import parse_line
from runtime.pointfresh import PointLine, revive_point_line
from tests.support.point_fakes import board, bound, canvas, kept_after, pictured
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import pixels_for


def test_a_point_line_on_a_surface_survives_a_whole_window_picture() -> None:
    planned, fresh = board(), board()
    pixels = pixels_for(planned)
    picture = pictured(planned, pixels)
    assert picture.element_id == 3 and planned.get(3).role == "AXWindow"

    kept = kept_after(planned, fresh, pixels, "drag #1 300 200 320 220")

    assert kept is not None and kept.target == 1


def test_a_point_line_on_a_surface_is_stale_when_its_pictured_region_changed() -> None:
    planned = board()
    pixels = pixels_for(planned)
    picture = pictured(planned, pixels)
    pixels.image.paste("black", (600, 400, 720, 480))
    request = picture_request(PictureReader(board()), pixels, lambda: True)

    kept = revive_point_line(PointLine(parse_line("drag #1 300 200 320 220"), planned, board(), picture, request))

    assert kept is None


def test_a_point_line_is_dropped_when_the_fresh_picture_shows_a_different_element() -> None:
    planned = bound(canvas(1, handle="c1", seen=False))
    fresh = bound(canvas(1, handle="c1", seen=False), canvas(2, handle="c2", seen=False))
    pixels = pixels_for(planned)

    kept = kept_after(planned, fresh, pixels, "press #1 300 200")

    assert kept is None


def test_an_oversized_point_is_clamped_before_the_picture_is_cropped() -> None:
    planned, fresh = board(), board()
    pixels = pixels_for(planned)

    kept = kept_after(planned, fresh, pixels, "press #1 999999999999 999999999999")

    assert kept is not None


def test_comparing_the_place_of_each_click_takes_no_picture_from_the_planner() -> None:
    planned = board()
    pixels = pixels_for(planned)
    picture = pictured(planned, pixels)
    request = picture_request(PictureReader(board()), pixels, lambda: True)
    left = request.budget.remaining

    for _ in range(left + 3):
        line = PointLine(parse_line("press #1 300 200"), planned, board(), picture, request)
        assert revive_point_line(line) is not None

    assert request.budget.remaining == left
