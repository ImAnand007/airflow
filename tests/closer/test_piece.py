from __future__ import annotations

import pytest
from PIL import Image

from runtime.actions import parse_line
from runtime.closer.piece import FEWEST_TIMES_LARGER, HIGHEST_IN_PIXELS, MOST_TIMES_LARGER, cut
from runtime.closer.points import in_the_window
from runtime.pictureencoding import Picture, part_of_image
from runtime.snapshot import Element

RETINA = 2
WINDOW = [40.0, 30.0, 800.0, 600.0]
SHOWN = Element(1, "AXImage", "canvas", "", frame=[100.0, 100.0, 600.0, 400.0])
WHITE, BLACK, BLUE = (255, 255, 255), (0, 0, 0), (0, 0, 255)


def capture() -> Image.Image:
    return Image.new("RGB", (int(WINDOW[2]) * RETINA, int(WINDOW[3]) * RETINA), WHITE)


def dotted(image: Image.Image, x: float, y: float, color: tuple[int, int, int] = BLUE) -> None:
    """Paint one point of the picture, which on a Retina capture is two pixels wide and high."""
    left = round((SHOWN.frame[0] - WINDOW[0] + x) * RETINA)
    top = round((SHOWN.frame[1] - WINDOW[1] + y) * RETINA)
    image.paste(color, (left, top, left + RETINA, top + RETINA))


def is_blue(color: tuple[int, ...]) -> bool:
    return color[2] > 150 and color[0] < 120


def test_a_part_shows_what_one_pixel_a_point_loses() -> None:
    image = capture()
    for column in range(0, image.width, 2):                      # lines of half a point, with half a point between them
        image.paste(BLACK, (column, 0, column + 1, image.height))

    plain = part_of_image(image, WINDOW, SHOWN).convert("L").crop((210, 110, 240, 140)).getextrema()
    piece = cut(image, WINDOW, SHOWN, (300.0, 200.0, 100.0, 80.0))
    larger = piece.image.convert("L").crop((60, 60, 90, 90)).getextrema()

    assert plain[1] - plain[0] < 40
    assert larger[1] - larger[0] > 150


def test_a_place_on_the_part_is_the_same_place_of_the_picture() -> None:
    image = capture()
    dotted(image, 247, 133)

    piece = cut(image, WINDOW, SHOWN, (300.0, 200.0, 100.0, 80.0))
    across, down = (247.5 - piece.part[0]) * piece.scale, (133.5 - piece.part[1]) * piece.scale

    assert piece.part == (200, 100, 100, 80)
    assert is_blue(piece.image.getpixel((round(across), round(down))))
    assert piece.place_of(across - 2, down - 2) == (247, 133)


def test_a_part_is_no_wider_than_the_picture_it_goes_under() -> None:
    for region in ((300.0, 200.0, 60.0, 40.0), (100.0, 100.0, 450.0, 60.0), (150.0, 100.0, 90.0, 400.0)):
        piece = cut(capture(), WINDOW, SHOWN, region)

        assert piece.image.width <= SHOWN.frame[2] and piece.image.height <= HIGHEST_IN_PIXELS
        assert FEWEST_TIMES_LARGER <= piece.scale <= MOST_TIMES_LARGER


def test_almost_the_whole_picture_is_not_sent_again() -> None:
    assert cut(capture(), WINDOW, SHOWN, tuple(SHOWN.frame)) is None


def test_a_part_that_is_not_in_the_picture_is_not_cut() -> None:
    assert cut(capture(), WINDOW, SHOWN, (2000.0, 100.0, 50.0, 50.0)) is None


def test_a_pixel_outside_the_part_is_no_place() -> None:
    piece = cut(capture(), WINDOW, SHOWN, (300.0, 200.0, 100.0, 80.0))

    assert piece.place_of(piece.image.width, 0) is None
    assert piece.place_of(0, -1) is None


@pytest.mark.parametrize(("line", "is_run_as"), [
    ("press #1 40 520", "press #1 210 105"), ("hit #1 40 520 green", "hit #1 210 105 green"),
    ("hit #1 40 520 200 100 80 560", "hit #1 210 105 200 100 220 115"), ("place #1 40 3", "place #1 40 3")])
def test_every_point_of_a_line_counted_on_the_part_is_the_place_it_shows(line: str, is_run_as: str) -> None:
    piece = cut(capture(), WINDOW, SHOWN, (300.0, 200.0, 100.0, 80.0))
    picture = Picture("", 1, 600, 500, 1.0, closer=piece)

    assert [action.line() for action in in_the_window([parse_line(line)], picture)] == [is_run_as]


def test_a_native_capture_is_cut_at_the_same_place() -> None:
    quartz = pytest.importorskip("Quartz")
    image = capture()
    dotted(image, 247, 133)
    raw = image.convert("RGBA").tobytes()
    provider = quartz.CGDataProviderCreateWithData(None, raw, len(raw), None)
    native = quartz.CGImageCreate(image.width, image.height, 8, 32, image.width * 4,
                                  quartz.CGColorSpaceCreateDeviceRGB(), quartz.kCGImageAlphaNoneSkipLast, provider,
                                  None, False, quartz.kCGRenderingIntentDefault)

    piece = cut(native, WINDOW, SHOWN, (300.0, 200.0, 100.0, 80.0))

    assert is_blue(piece.image.getpixel((round(47.5 * piece.scale), round(33.5 * piece.scale))))
