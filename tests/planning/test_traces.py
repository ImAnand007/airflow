from time import perf_counter

import pytest
from PIL import Image, ImageDraw

from runtime.actions import parse_line
from runtime.pictureencoding import render_picture
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot


def _changed(line: str, image: Image.Image) -> bool:
    frame = [0, 0, *image.size]
    canvas = Element(1, "AXWindow", "canvas", "", frame=frame, seen=True)
    snapshot = Snapshot({"pid": 1}, elements=[canvas])
    progress = Progress(Report("en", "Orion"), [], None)
    empty = Image.new("RGB", image.size)
    assert progress.observe(snapshot, render_picture(empty, frame, canvas, perf_counter()))
    progress.applied(parse_line(line), snapshot)
    assert progress.observe(snapshot, render_picture(image, frame, canvas, perf_counter()))
    return progress.has_new_effect


@pytest.mark.parametrize("x", range(240, 248))
def test_a_blinking_insertion_caret_cannot_verify_a_click(x: int) -> None:
    image = Image.new("RGB", (640, 400))
    image.paste("white", (x, 135, x + 2, 157))
    assert not _changed(f"press #1 {x} 143", image)


@pytest.mark.parametrize("start", [(80, 240), (320, 40), (120, 40), (500, 300), (320, 380)])
@pytest.mark.parametrize("offset", range(4))
def test_thin_marks_along_the_drag_path_are_visible(start: tuple[int, int], offset: int) -> None:
    image = Image.new("RGB", (640, 400))
    end = (320 + offset, 240 + offset)
    ImageDraw.Draw(image).line([start, end], fill="white", width=2)
    assert _changed(f"drag #1 {start[0]} {start[1]} {end[0]} {end[1]}", image)


def test_a_large_low_contrast_edit_is_visible() -> None:
    image = Image.new("RGB", (640, 400))
    image.paste((24, 24, 24), (210, 120, 250, 160))
    assert _changed("press #1 230 140", image)


def test_a_distant_thin_line_is_not_a_gesture_result() -> None:
    image = Image.new("RGB", (640, 400))
    image.paste("white", (80, 28, 320, 30))
    assert not _changed("drag #1 80 240 320 240", image)


@pytest.mark.parametrize("offset", range(5))
def test_a_small_solid_marker_survives_high_resolution_downsampling(offset: int) -> None:
    image = Image.new("RGB", (2560, 1440))
    x = 320 + offset
    image.paste((200, 200, 200), (x, 261, x + 8, 269))
    assert _changed(f"press #1 {x + 4} 265", image)


@pytest.mark.parametrize("offset", [(23, 0), (-23, 0), (0, 23), (0, -23), (19, 19)])
@pytest.mark.parametrize("line", ["press #1 270 190", "drag #1 80 190 270 190"])
def test_a_neighboring_indicator_cannot_verify_the_target(line: str, offset: tuple[int, int]) -> None:
    image = Image.new("RGB", (640, 400))
    x, y = 270 + offset[0], 190 + offset[1]
    ImageDraw.Draw(image).ellipse((x - 10, y - 10, x + 10, y + 10), fill="white")
    assert not _changed(line, image)


@pytest.mark.parametrize("radius", [13, 21, 29])
def test_a_selection_outline_can_surround_the_click_without_covering_its_center(radius: int) -> None:
    image = Image.new("RGB", (640, 400))
    ImageDraw.Draw(image).rectangle((270 - radius, 190 - radius, 270 + radius, 190 + radius), outline="white", width=2)
    assert _changed("press #1 270 190", image)


def test_a_single_cursor_cannot_turn_a_nearby_animation_into_a_target_change() -> None:
    image = Image.new("RGB", (640, 400))
    image.paste("white", (270, 180, 272, 202))
    image.paste("white", (288, 175, 308, 205))
    assert not _changed("press #1 270 190", image)


def test_an_eight_point_marker_survives_a_4k_capture() -> None:
    image = Image.new("RGB", (3840, 2160))
    image.paste((184, 184, 184), (1916, 1076, 1924, 1084))
    assert _changed("press #1 1920 1080", image)


def test_isolated_specks_do_not_form_a_selection_outline() -> None:
    image = Image.new("RGB", (640, 400))
    for x, y in [(250, 190), (290, 190), (270, 170), (270, 210)]:
        image.paste("white", (x, y, x + 2, y + 2))
    assert not _changed("press #1 270 190", image)


@pytest.mark.parametrize("x", range(320, 324))
@pytest.mark.parametrize("offset", [-14, 14])
def test_a_dense_row_does_not_credit_a_neighboring_tile(x: int, offset: int) -> None:
    image = Image.new("RGB", (640, 400))
    center = x + offset
    image.paste("white", (center - 9, 188, center + 9, 206))
    assert not _changed(f"press #1 {x} 197", image)


@pytest.mark.parametrize("size", [(641, 481), (642, 482), (643, 483)])
def test_partial_edge_samples_do_not_shift_click_coordinates(size: tuple[int, int]) -> None:
    image = Image.new("RGB", size)
    image.paste("white", (615, 409, 633, 427))
    assert not _changed("press #1 610 418", image)
    assert _changed("press #1 625 418", image)
