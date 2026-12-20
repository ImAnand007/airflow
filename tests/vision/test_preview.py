from dataclasses import replace
from time import perf_counter

import pytest
from PIL import Image

from runtime.pictureencoding import encode_jpeg_data_url, marked, render_picture
from runtime.picturepreview import MAX_SAMPLE_SIZE, THUMBNAIL
from runtime.progress.screen import Screen
from runtime.snapshot import Element, Snapshot


@pytest.mark.parametrize("size", [(640, 400), (1919, 1079), (2560, 1440)])
def test_previews_are_bounded_and_keep_the_transmitted_picture_unchanged(size: tuple[int, int]) -> None:
    frame = [0, 0, *size]
    target = Element(2, "AXWindow", "canvas", "", frame=frame, seen=True)
    snapshot = Snapshot({"pid": 42}, elements=[target])
    image = Image.new("RGB", size, "#101030")
    picture = render_picture(image, frame, target, perf_counter())
    assert picture.data_url == encode_jpeg_data_url(marked(image.copy()))

    view = Screen.read(snapshot, picture)
    assert picture.preview and view.detail
    assert view.detail.pixels is picture.preview.colors
    assert view.pixels is picture.preview.thumbnail
    assert len(view.pixels) == THUMBNAIL[0] * THUMBNAIL[1]
    assert len(view.detail.pixels) <= MAX_SAMPLE_SIZE[0] * MAX_SAMPLE_SIZE[1] * 3
    assert "data:image/" not in repr(picture.preview)
    assert "data:image/" not in repr(view)


def test_an_external_picture_without_a_preview_is_still_checked() -> None:
    frame = [0, 0, 640, 400]
    target = Element(1, "AXImage", "canvas", "", frame=frame, handle="image")
    snapshot = Snapshot({"pid": 42}, elements=[target])
    image = Image.new("RGB", (640, 400))
    picture = render_picture(image, frame, target, perf_counter())
    view = Screen.read(snapshot, replace(picture, preview=None))
    assert view.pixels and view.detail and view.detail.surface.identifier == 1
