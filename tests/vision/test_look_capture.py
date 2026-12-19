"""The picture taken from the pixels of a window: a crop and a scale before anything is encoded.

Every image here is built in memory: no screen is captured.
"""
import base64
import io
from collections.abc import Callable, Sequence

import pytest
from PIL import Image

from runtime import look
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen

WINDOW = [0.0, 0.0, 1512.0, 982.0]
ELEMENT = [100.0, 100.0, 600.0, 400.0]
BLOCK = [150.0, 150.0, 50.0, 50.0]
PIXELS_PER_POINT = 2
WINDOW_NUMBER = 42
BOARD = Binding("board", (0,), "page", "https://board.example.org/")


class PictureReader:
    AS = None

    def __init__(self, snapshot: Snapshot) -> None:
        assert snapshot.binding is not None
        self.binding = snapshot.binding
        self.snapshot = snapshot
        self.ax = self

    def front(self) -> dict[str, object]:
        """Return the selected application."""
        return dict(self.snapshot.app)

    def actual_front(self) -> dict[str, object]:
        """Report the foreground application on each live check."""
        return self.front()

    def app_element(self, pid: int) -> int:
        """Resolve the synthetic application handle."""
        assert pid == self.snapshot.app["pid"]
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        """Expose the focused window and the path to its active tab."""
        if handle == self.snapshot.app["pid"] and name == "AXFocusedWindow":
            return self.binding.window
        if handle == self.binding.window and name == "AXChildren" and self.binding.page:
            return [self.binding.page]

        return None

    def attr(self, handle: object, name: str) -> object:
        """Resolve the native window number or active page address."""
        if handle == self.binding.window and name == "AXWindowNumber":
            return WINDOW_NUMBER
        if handle == self.binding.page and name == "AXURL":
            return self.binding.url

        return None

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        """Expose the active document and revalidate live control roles."""
        if handle == self.binding.window:
            return {"AXRole": "AXWindow", "AXChildren": self.attr_raw(handle, "AXChildren")}
        if self.binding.page and handle == self.binding.page:
            return {"AXRole": "AXWebArea", "AXURL": self.binding.url}

        control = next((element for element in self.snapshot.elements if element.handle == handle), None)
        return {"AXRole": control.role} if control else {}

    def window(self, pid: int, limits: object) -> tuple[dict[str, object], dict[str, object]]:
        """Rebuild a fresh tree without any synthetic picture elements."""
        assert pid == self.snapshot.app["pid"]
        children: list[dict[str, object]] = [
            {"role": element.role, "_ax": element.handle, "frame": element.frame, "in_web": element.in_web,
             "title": "" if element.kind == "canvas" else element.label}
            for element in self.snapshot.elements if not element.seen
        ]
        if self.binding.page:
            children = [{"role": "AXWebArea", "_ax": self.binding.page, "url": self.binding.url, "children": children}]

        tree = {"role": "AXWindow", "_ax": self.binding.window, "children": children}
        return {"title": self.snapshot.window, "tree": tree}, {}

    def menu_tree(self, pid: int, limits: object) -> tuple[None, dict[str, object]]:
        """Keep the synthetic menu bar empty."""
        return None, {}

    def pump(self, seconds: float) -> None:
        """Settle immediately without a platform event loop."""
        assert seconds >= 0


class WindowPixels:
    def __init__(self, pid: int, image: object, frame: list[float]) -> None:
        self.pid = pid
        self.image = image
        self.frame = frame
        self.grabs = 0
        self.reads = 0
        self.levels: list[str] = []

    def available(self) -> bool:
        """Allow synthetic capture."""
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        """Locate the process's sole native window."""
        return (WINDOW_NUMBER, self.frame.copy()) if pid == self.pid else None

    def grab(self, pid: int) -> tuple[object, None]:
        """Reject capture by process alone."""
        raise AssertionError("An exact window number is required")

    def grab_window(self, window_number: int) -> object:
        """Return only the requested native window image."""
        assert window_number == WINDOW_NUMBER
        self.grabs += 1
        return self.image

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        """Report readable text from the exact capture."""
        assert image is self.image
        self.reads += 1
        self.levels.append(level)
        return [("Draw", [0.1, 0.1, 0.2, 0.1])]


def picture_request(reader: PictureReader, pixels: WindowPixels, consent: Callable[[], bool]) -> look.PictureRequest:
    """Use the same guarded screen for every turn of one request."""
    return look.PictureRequest(PictureScreen(reader, consent, lambda: pixels), PictureBudget())


def render(snapshot: Snapshot, pixels: WindowPixels) -> look.Picture:
    """Require an authorized picture from the injected window."""
    request = picture_request(PictureReader(snapshot), pixels, lambda: True)
    picture = request.take(snapshot)

    assert picture is not None
    assert request.ok_to_send(snapshot, picture)
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    return picture


@pytest.fixture
def quartz():
    return pytest.importorskip("Quartz")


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
