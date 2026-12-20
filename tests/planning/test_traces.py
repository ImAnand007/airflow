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
