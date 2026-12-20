from runtime.progress.screen import BRIGHTNESS_CHANGE, THUMBNAIL, visibly_different


def _blank_image() -> bytearray:
    return bytearray(THUMBNAIL[0] * THUMBNAIL[1])


def _paint(image: bytearray, region: tuple[int, int, int, int], brightness: int) -> None:
    left, top, width, height = region
    for row in range(top, top + height):
        start = row * THUMBNAIL[0] + left
        image[start:start + width] = bytes([brightness]) * width


def test_identical_thumbnails_are_not_a_change() -> None:
    image = bytes(_blank_image())

    assert not visibly_different(image, image)


def test_a_small_local_change_is_reported() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (4, 4, 4, 4), 255)

    assert visibly_different(before, bytes(after))


def test_the_smallest_wide_enough_region_is_reported() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (4, 4, 3, 2), 255)

    assert visibly_different(before, bytes(after))


def test_a_two_by_two_speck_is_not_a_change() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (10, 10, 2, 2), 255)

    assert not visibly_different(before, bytes(after))


def test_a_blinking_cursor_line_is_not_a_change() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (20, 8, 1, 12), 255)

    assert not visibly_different(before, bytes(after))


def test_scattered_noise_is_not_a_change() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    for row in range(1, THUMBNAIL[1], 4):
        for column in range(1, THUMBNAIL[0], 4):
            _paint(after, (column, row, 1, 1), 255)

    assert not visibly_different(before, bytes(after))


def test_a_larger_repainted_region_is_a_change() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (0, 0, 16, 10), 200)

    assert visibly_different(before, bytes(after))


def test_a_change_at_the_brightness_threshold_is_ignored() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (4, 4, 8, 8), BRIGHTNESS_CHANGE)

    assert not visibly_different(before, bytes(after))


def test_a_long_horizontal_status_line_can_show_progress() -> None:
    before = bytes(_blank_image())
    after = _blank_image()
    _paint(after, (4, 4, 48, 1), 255)

    assert visibly_different(before, bytes(after))
