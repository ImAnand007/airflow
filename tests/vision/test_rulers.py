from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from runtime import look, rulers
from runtime.pictureencoding import part_of_pillow_image

ORIGINAL_GRID_EVERY_IN_POINTS = 50
ORIGINAL_GRID_ALPHA = 70
ORIGINAL_RULER_COLOR = (255, 0, 80)
PICTURE_PATTERN_IN_PIXELS = 256


def synthetic_picture(width: int, height: int, seed: int) -> Image.Image:
    """Build a deterministic picture with varied pixel values."""
    pattern_width = min(width, PICTURE_PATTERN_IN_PIXELS)
    pattern_height = min(height, PICTURE_PATTERN_IN_PIXELS)
    values = bytearray()
    for y in range(pattern_height):
        for x in range(pattern_width):
            values.extend((
                (x * 7 + y * 3 + seed) % 256,
                (x * 11 + y * 5 + seed * 2) % 256,
                (x * 13 + y * 17 + seed * 3) % 256,
            ))
    pattern = Image.frombytes("RGB", (pattern_width, pattern_height), bytes(values))
    if (pattern_width, pattern_height) == (width, height):
        return pattern
    picture = Image.new("RGB", (width, height))
    for top in range(0, height, pattern_height):
        for left in range(0, width, pattern_width):
            picture.paste(pattern, (left, top))
    return picture


def original_rulers(picture: Image.Image) -> Image.Image:
    """Draw the ruler overlay with the original algorithm on a copy."""
    drawn = picture.copy()
    pen = ImageDraw.Draw(drawn, "RGBA")
    faint = (*ORIGINAL_RULER_COLOR, ORIGINAL_GRID_ALPHA)
    for across in range(0, drawn.width, ORIGINAL_GRID_EVERY_IN_POINTS):
        if across:
            pen.line([(across, 0), (across, drawn.height)], fill=faint, width=1)
        pen.line([(across, 0), (across, 10)], fill=ORIGINAL_RULER_COLOR, width=2)
        pen.text((across + 3, 1), str(across), fill=ORIGINAL_RULER_COLOR)
    for down in range(ORIGINAL_GRID_EVERY_IN_POINTS, drawn.height, ORIGINAL_GRID_EVERY_IN_POINTS):
        pen.line([(0, down), (drawn.width, down)], fill=faint, width=1)
        pen.line([(0, down), (10, down)], fill=ORIGINAL_RULER_COLOR, width=2)
        pen.text((13, down - 6), str(down), fill=ORIGINAL_RULER_COLOR)
    return drawn


@pytest.mark.parametrize("size", [(32, 24), (137, 113), (257, 181), (1512, 784), (1512, 982)])
def test_the_drawn_rulers_match_the_original_algorithm_pixel_for_pixel(size: tuple[int, int]) -> None:
    original = synthetic_picture(*size, seed=7)
    expected = original_rulers(original)

    actual = look.marked(original.copy())

    assert actual.mode == expected.mode
    assert actual.size == expected.size
    assert actual.tobytes() == expected.tobytes()


def test_a_frame_drawn_after_another_of_the_same_size_keeps_only_its_own_pixels() -> None:
    first = synthetic_picture(137, 113, seed=1)
    second = synthetic_picture(137, 113, seed=2)
    expected_first = original_rulers(first).tobytes()
    expected_second = original_rulers(second).tobytes()

    first_drawn = look.marked(first.copy())
    second_drawn = look.marked(second.copy())

    assert first_drawn.tobytes() == expected_first
    assert second_drawn.tobytes() == expected_second
    assert first_drawn.tobytes() != second_drawn.tobytes()


def test_the_geometry_cache_keeps_only_a_bounded_number_of_sizes() -> None:
    rulers._geometry.cache_clear()

    for index in range(rulers.RULER_GEOMETRY_CACHE_SIZE + 4):
        look.marked(synthetic_picture(20 + index, 20 + index, seed=index))

    assert rulers._geometry.cache_info().currsize == rulers.RULER_GEOMETRY_CACHE_SIZE


def test_the_label_mask_cache_keeps_only_a_bounded_number_of_labels() -> None:
    rulers._label_mask.cache_clear()

    for number in range(rulers.RULER_LABEL_CACHE_SIZE + 4):
        rulers._label_mask(str(number))

    assert rulers._label_mask.cache_info().currsize == rulers.RULER_LABEL_CACHE_SIZE


def draw_together(picture: Image.Image, barrier: Barrier) -> bytes:
    """Draw one frame after all worker threads arrive."""
    barrier.wait()
    return look.marked(picture.copy()).tobytes()


def test_concurrent_drawing_keeps_each_frame_exact() -> None:
    pictures = [synthetic_picture(137, 113, seed) for seed in range(4)]
    pictures += [synthetic_picture(257, 181, seed) for seed in range(4)]
    expected = [original_rulers(picture).tobytes() for picture in pictures]
    barrier = Barrier(len(pictures))

    with ThreadPoolExecutor(max_workers=len(pictures)) as workers:
        drawn = list(workers.map(lambda picture: draw_together(picture, barrier), pictures))

    assert drawn == expected


class _AlreadyRgb:
    mode = "RGB"

    def convert(self, mode: str) -> object:
        raise AssertionError("RGB pictures must not be converted again")


class _StubWindow:
    width = 800

    def crop(self, box: tuple[int, int, int, int]) -> _StubWindow:
        return self

    def resize(self, size: tuple[int, int], resample: int) -> _AlreadyRgb:
        return _AlreadyRgb()


def test_an_rgb_pillow_picture_is_not_converted_again() -> None:
    shown = SimpleNamespace(frame=[0.0, 0.0, 800.0, 600.0])

    part = part_of_pillow_image(_StubWindow(), [0.0, 0.0, 800.0, 600.0], shown)

    assert isinstance(part, _AlreadyRgb)
