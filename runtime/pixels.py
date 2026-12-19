from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image

MAX_WINDOW_NUMBER = (1 << 32) - 1
BITS_PER_COMPONENT = 8
COMPONENTS = 4
RAW_MODE = "BGRX"


class WindowGraphics(Protocol):
    CGRectNull: object
    kCGWindowListOptionIncludingWindow: int
    kCGWindowImageBoundsIgnoreFraming: int
    kCGWindowImageBestResolution: int

    def CGWindowListCreateImage(self, bounds: object, selection: int, number: int, options: int) -> object | None: ...


def grab_window(window_number: int, graphics: WindowGraphics) -> object | None:
    """Capture one non-null Core Graphics window ID without a process lookup."""
    if type(window_number) is not int or not 0 < window_number <= MAX_WINDOW_NUMBER:
        return None

    try:
        return graphics.CGWindowListCreateImage(
            graphics.CGRectNull,
            graphics.kCGWindowListOptionIncludingWindow,
            window_number,
            graphics.kCGWindowImageBoundsIgnoreFraming | graphics.kCGWindowImageBestResolution,
        )
    except (AttributeError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        return None


def crop_in_points(image, window_frame: list, element_frame: list):
    """The part of a full-resolution window image an element covers, drawn at one pixel a point.

    The crop and the scale happen on the pixels inside Core Graphics, so a Retina window is never
    copied or encoded whole. An element that reaches past the image is cut to what is there, and
    what is not there stays black.

    Args:
        image: The window as Core Graphics sees it, in pixels.
        window_frame: The window on screen, [x, y, width, height] in points.
        element_frame: The element inside it, [x, y, width, height] in points.

    Returns:
        A Core Graphics image of the element, one pixel a point.
    """
    import Quartz
    width, height = int(Quartz.CGImageGetWidth(image)), int(Quartz.CGImageGetHeight(image))
    scale = width / window_frame[2]
    crop = _crop_in_pixels(element_frame, window_frame, scale)
    kept = _inside_the_image(crop, width, height)
    context = _point_sized_context(round(element_frame[2]), round(element_frame[3]))
    if kept is not None:
        source = Quartz.CGImageCreateWithImageInRect(image, Quartz.CGRectMake(*kept))
        # The context counts from its bottom-left corner: what was cut off below, not above, is
        # what lifts the kept part.
        below = (crop[1] + crop[3]) - (kept[1] + kept[3])
        place = Quartz.CGRectMake((kept[0] - crop[0]) / scale, below / scale, kept[2] / scale, kept[3] / scale)
        Quartz.CGContextSetInterpolationQuality(context, Quartz.kCGInterpolationHigh)
        Quartz.CGContextDrawImage(context, place, source)

    return Quartz.CGBitmapContextCreateImage(context)


def as_rgb_image(image: object) -> Image.Image:
    """A Core Graphics image as an RGB Pillow one, straight from its bytes: no PNG round trip.

    Only for the images `crop_in_points` makes, which are in the byte order its context writes.
    """
    import Quartz
    width = int(Quartz.CGImageGetWidth(image))
    height = int(Quartz.CGImageGetHeight(image))
    stride = int(Quartz.CGImageGetBytesPerRow(image))
    pixels = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image)))
    return decode_rgb_image(pixels, (width, height), stride)


def decode_rgb_image(pixels: bytes, size: tuple[int, int], stride: int) -> Image.Image:
    """Decode BGRX rows with a source stride into a packed RGB Pillow image."""
    from PIL import Image
    return Image.frombytes("RGB", size, pixels, "raw", RAW_MODE, stride, 1)


def _crop_in_pixels(element_frame: list, window_frame: list, scale: float) -> tuple[int, int, int, int]:
    return (round((element_frame[0] - window_frame[0]) * scale),
            round((element_frame[1] - window_frame[1]) * scale),
            round(element_frame[2] * scale),
            round(element_frame[3] * scale))


def _inside_the_image(crop: tuple[int, int, int, int], width: int, height: int) -> tuple[int, int, int, int] | None:
    left, top = max(crop[0], 0), max(crop[1], 0)
    right, bottom = min(crop[0] + crop[2], width), min(crop[1] + crop[3], height)
    if right <= left or bottom <= top:
        return None

    return left, top, right - left, bottom - top


def _point_sized_context(width: int, height: int):
    import Quartz
    return Quartz.CGBitmapContextCreate(None, width, height, BITS_PER_COMPONENT, width * COMPONENTS,
                                        Quartz.CGColorSpaceCreateDeviceRGB(),
                                        Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little)
