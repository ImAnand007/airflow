from __future__ import annotations

import random
from collections.abc import Callable

import pytest
from PIL import Image

from runtime.incremental.diff import changed_tiles, is_localized
from runtime.incremental.schema import PixelBox

TILE_SIZE_PIXELS = 32
BYTES_PER_RGB_PIXEL = 3
BASE_COLOR = (100, 100, 100)
SYNTHETIC_SIZE = (200, 100)


def _rows_differ(previous: bytes, current: bytes, stride: int, tile: PixelBox) -> bool:
    left, top, right, bottom = tile
    start_column = left * BYTES_PER_RGB_PIXEL
    end_column = right * BYTES_PER_RGB_PIXEL
    for row in range(top, bottom):
        start = row * stride + start_column
        end = row * stride + end_column
        if previous[start:end] != current[start:end]:
            return True

    return False


def _reference_changed_tiles(previous: Image.Image, current: Image.Image) -> PixelBox | None:
    width, height = current.size
    if previous.size != current.size:
        return (0, 0, width, height)

    previous_bytes = previous.tobytes()
    current_bytes = current.tobytes()
    if previous_bytes == current_bytes:
        return None

    changed_left, changed_top = width, height
    changed_right = changed_bottom = 0
    stride = width * BYTES_PER_RGB_PIXEL
    for top in range(0, height, TILE_SIZE_PIXELS):
        bottom = min(top + TILE_SIZE_PIXELS, height)
        for left in range(0, width, TILE_SIZE_PIXELS):
            right = min(left + TILE_SIZE_PIXELS, width)
            if not _rows_differ(previous_bytes, current_bytes, stride, (left, top, right, bottom)):
                continue

            changed_left = min(changed_left, left)
            changed_top = min(changed_top, top)
            changed_right = max(changed_right, right)
            changed_bottom = max(changed_bottom, bottom)

    if changed_right == 0:
        return None

    return (changed_left, changed_top, changed_right, changed_bottom)


def _tile_box_for_points(points: list[tuple[int, int]], size: tuple[int, int]) -> PixelBox | None:
    if not points:
        return None

    width, height = size
    columns = [x // TILE_SIZE_PIXELS for x, _ in points]
    rows = [y // TILE_SIZE_PIXELS for _, y in points]

    return (min(columns) * TILE_SIZE_PIXELS, min(rows) * TILE_SIZE_PIXELS,
            min((max(columns) + 1) * TILE_SIZE_PIXELS, width),
            min((max(rows) + 1) * TILE_SIZE_PIXELS, height))


def _random_color(generator: random.Random) -> tuple[int, int, int]:
    return (generator.randrange(256), generator.randrange(256), generator.randrange(256))


def _synthetic_frames() -> list[tuple[Image.Image, Image.Image, PixelBox | None]]:
    generator = random.Random(20261221)
    frames: list[tuple[Image.Image, Image.Image, PixelBox | None]] = []
    sizes = ((1, 1), (17, 33), (31, 31), (32, 32), (33, 65), (127, 65), SYNTHETIC_SIZE,
             (1280, 720))
    for width, height in sizes:
        base = Image.new("RGB", (width, height), BASE_COLOR)
        frames.append((base, base.copy(), None))

        for _ in range(6):
            changed = base.copy()
            points: list[tuple[int, int]] = []
            for _ in range(generator.randint(1, 4)):
                x = generator.randrange(width)
                y = generator.randrange(height)
                changed.putpixel((x, y), _random_color(generator))
                points.append((x, y))
            frames.append((base, changed, _tile_box_for_points(points, base.size)))

        edge = base.copy()
        edge.putpixel((width - 1, height - 1), (101, 100, 100))
        edge_box = ((width - 1) // TILE_SIZE_PIXELS * TILE_SIZE_PIXELS,
                    (height - 1) // TILE_SIZE_PIXELS * TILE_SIZE_PIXELS, width, height)
        frames.append((base, edge, edge_box))

    previous = Image.new("RGB", (10, 10), BASE_COLOR)
    frames.append((previous, Image.new("RGB", (13, 7), BASE_COLOR), (0, 0, 13, 7)))

    return frames


def _changed_at(points: list[tuple[int, int, tuple[int, int, int]]],
                size: tuple[int, int] = SYNTHETIC_SIZE) -> tuple[Image.Image, Image.Image]:
    base = Image.new("RGB", size, BASE_COLOR)
    changed = base.copy()
    for x, y, color in points:
        changed.putpixel((x, y), color)

    return base, changed


def test_equal_frames_return_no_changed_tiles() -> None:
    base, changed = _changed_at([], (65, 33))

    assert changed_tiles(base, changed) is None


@pytest.mark.parametrize(("x", "y", "expected"), [
    (0, 0, (0, 0, 32, 32)),
    (31, 31, (0, 0, 32, 32)),
    (32, 31, (32, 0, 64, 32)),
    (31, 32, (0, 32, 32, 64)),
    (32, 32, (32, 32, 64, 64)),
])
def test_single_changed_pixel_maps_to_its_exact_tile(x: int, y: int, expected: PixelBox) -> None:
    base, changed = _changed_at([(x, y, (101, 100, 100))], (96, 64))

    assert changed_tiles(base, changed) == expected


@pytest.mark.parametrize(("size", "point", "expected"), [
    ((65, 33), (64, 32), (64, 32, 65, 33)),
    ((33, 17), (32, 0), (32, 0, 33, 17)),
    ((17, 33), (0, 32), (0, 32, 17, 33)),
    ((1, 1), (0, 0), (0, 0, 1, 1)),
])
def test_changes_on_odd_sized_edges_clip_to_the_image(size: tuple[int, int],
                                                       point: tuple[int, int],
                                                       expected: PixelBox) -> None:
    base, changed = _changed_at([(point[0], point[1], (101, 100, 100))], size)

    assert changed_tiles(base, changed) == expected


@pytest.mark.parametrize("color", [(101, 100, 100), (100, 100, 101)])
def test_tiny_red_or_blue_only_change_changes_its_tile(color: tuple[int, int, int]) -> None:
    base, changed = _changed_at([(70, 40, color)], (100, 70))

    assert changed_tiles(base, changed) == (64, 32, 96, 64)


def test_equal_luminance_rgb_change_still_changes_its_tile() -> None:
    # Both colors have the same 77 * red + 150 * green + 29 * blue luminance.
    base = Image.new("RGB", (96, 64), (50, 150, 100))
    changed = base.copy()
    changed.putpixel((40, 40), (200, 73, 100))

    assert changed_tiles(base, changed) == (32, 32, 64, 64)


def test_size_mismatch_returns_the_whole_current_image_box() -> None:
    previous = Image.new("RGB", (10, 10), BASE_COLOR)
    current = Image.new("RGB", (13, 7), BASE_COLOR)

    assert changed_tiles(previous, current) == (0, 0, 13, 7)


def test_full_frame_change_stays_full_and_is_not_localized() -> None:
    previous = Image.new("RGB", SYNTHETIC_SIZE, (10, 20, 30))
    current = Image.new("RGB", SYNTHETIC_SIZE, (200, 200, 200))

    changed = changed_tiles(previous, current)

    assert changed == (0, 0, 200, 100)
    assert changed is not None
    assert not is_localized(changed, current.size)


@pytest.mark.parametrize("implementation", [changed_tiles, _reference_changed_tiles],
                         ids=["difference", "tile-walk"])
def test_synthetic_frames_match_expected_changed_tiles(
        implementation: Callable[[Image.Image, Image.Image], PixelBox | None]) -> None:
    for previous, current, expected in _synthetic_frames():
        assert implementation(previous, current) == expected
