"""The picture taken from the pixels of a window: a crop and a scale before anything is encoded.

Every image here is built in memory: no screen is captured.
"""
import base64
import io

import pytest
from PIL import Image

from runtime import look
from runtime.axtree import Element, Snapshot
from runtime.fast import config
from tests.support.vision_capture import BOARD, WINDOW, WindowPixels, render

ELEMENT = [100.0, 100.0, 600.0, 400.0]
BLOCK = [150.0, 150.0, 50.0, 50.0]
PIXELS_PER_POINT = 2


@pytest.fixture
def quartz():
    return pytest.importorskip("Quartz")


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: a capture reads the window's pixels before sending."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


def surface() -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Board",
                    binding=BOARD, elements=[Element(1, "AXImage", "canvas", "drawing surface 600 wide 400 high",
                                                     frame=ELEMENT, in_web=True, handle="canvas")])


def synthetic(quartz, block: list | None = None):
    """A window image at twice the points, white, with a red block where `block` says."""
    width, height = int(WINDOW[2]) * PIXELS_PER_POINT, int(WINDOW[3]) * PIXELS_PER_POINT
    context = quartz.CGBitmapContextCreate(None, width, height, 8, width * 4, quartz.CGColorSpaceCreateDeviceRGB(),
                                           quartz.kCGImageAlphaNoneSkipFirst | quartz.kCGBitmapByteOrder32Little)
    quartz.CGContextSetRGBFillColor(context, 1.0, 1.0, 1.0, 1.0)
    quartz.CGContextFillRect(context, quartz.CGRectMake(0, 0, width, height))
    if block is not None:
        quartz.CGContextSetRGBFillColor(context, 1.0, 0.0, 0.0, 1.0)
        quartz.CGContextFillRect(context, block_in_pixels(quartz, height, block))

    return quartz.CGBitmapContextCreateImage(context)


def block_in_pixels(quartz, image_height: int, block: list):
    """A block of the window, from its top-left corner in points, as Core Graphics draws it."""
    return quartz.CGRectMake(block[0] * PIXELS_PER_POINT, image_height - (block[1] + block[3]) * PIXELS_PER_POINT,
                             block[2] * PIXELS_PER_POINT, block[3] * PIXELS_PER_POINT)


def taken(image: object) -> look.Picture:
    """Capture a synthetic Retina window through the real picture request."""
    snapshot = surface()
    return render(snapshot, WindowPixels(snapshot.app["pid"], image, WINDOW))


def decoded(picture) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(picture.data_url.split(",", 1)[1])))


def is_red(pixel: tuple) -> bool:
    return pixel[0] > 180 and pixel[1] < 100 and pixel[2] < 130


def has_red_near(image: Image.Image, x: int, y: int) -> bool:
    return any(is_red(image.getpixel((x + across, y + down))) for across in range(6) for down in range(6))


def test_the_picture_is_the_element_in_points_for_a_crop_of_a_retina_image(quartz):
    picture = taken(synthetic(quartz, BLOCK))

    assert (picture.width, picture.height) == (600, 400)


def test_the_picture_shows_the_region_the_element_covers(quartz):
    shown = decoded(taken(synthetic(quartz, BLOCK)))

    block_centre = (int(BLOCK[0] - ELEMENT[0] + BLOCK[2] / 2), int(BLOCK[1] - ELEMENT[1] + BLOCK[3] / 2))
    assert is_red(shown.getpixel(block_centre))
    assert shown.getpixel((525, 375)) == pytest.approx((255, 255, 255), abs=12)      # between the faint lines


def test_the_picture_is_a_jpeg(quartz):
    picture = taken(synthetic(quartz, BLOCK))

    assert picture.data_url.startswith("data:image/jpeg;base64,")
    assert decoded(picture).format == "JPEG"


def test_the_rulers_are_drawn_at_the_hundreds(quartz):
    shown = decoded(taken(synthetic(quartz)))

    assert has_red_near(shown, 0, 0)
    assert has_red_near(shown, 100, 0)
    assert has_red_near(shown, 0, 100)
    assert not has_red_near(shown, 325, 325)


def test_a_pillow_image_is_still_taken_as_the_window():
    picture = taken(Image.new("RGB", (3024, 1964), (255, 255, 255)))

    assert (picture.width, picture.height) == (600, 400)


def test_an_element_that_reaches_below_its_window_keeps_what_is_there_at_its_own_place(quartz):
    from PIL import Image

    from runtime import pixels
    window = Image.new("RGB", (1600, 1200), (255, 0, 0))                # an 800 x 600 point window at 2x: red on top,
    window.paste((0, 0, 255), (0, 600, 1600, 1200))                     # blue from 300 points down
    raw = window.convert("RGBA").tobytes()
    provider = quartz.CGDataProviderCreateWithData(None, raw, len(raw), None)
    image = quartz.CGImageCreate(1600, 1200, 8, 32, 1600 * 4, quartz.CGColorSpaceCreateDeviceRGB(),
                                 quartz.kCGImageAlphaNoneSkipLast, provider, None, False, quartz.kCGRenderingIntentDefault)

    part = pixels.as_rgb_image(pixels.crop_in_points(image, [0.0, 0.0, 800.0, 600.0], [0.0, 100.0, 800.0, 700.0])).convert("RGB")

    red, blue, nothing = part.getpixel((10, 100)), part.getpixel((10, 300)), part.getpixel((10, 600))
    assert part.size == (800, 700)
    assert red[0] > 200 and red[2] < 60            # 200 points into the window: still red
    assert blue[2] > 200 and blue[0] < 60          # 400 points into the window: blue
    assert max(nothing) < 30                       # below the window there is nothing to show


def test_a_browser_in_full_screen_is_pictured_by_its_page_and_not_by_its_toolbar():
    from runtime import vision
    toolbar, page = (37403, [0.0, 33.0, 1512.0, 124.0]), (35084, [0.0, 121.0, 1512.0, 861.0])

    assert vision.the_focused([toolbar, page], [0.0, 121.0, 1512.0, 861.0]) == page


def test_the_frontmost_window_is_taken_when_the_focused_one_is_not_known_or_is_elsewhere():
    from runtime import vision
    dialog, main = (2, [500.0, 300.0, 400.0, 300.0]), (1, [0.0, 33.0, 1512.0, 900.0])

    assert vision.the_focused([dialog, main], None) == dialog
    assert vision.the_focused([dialog, main], [500.0, 300.0, 400.0, 300.0]) == dialog
    assert vision.the_focused([dialog, main], [3000.0, 0.0, 100.0, 100.0]) == dialog
    assert vision.the_focused([], None) is None
