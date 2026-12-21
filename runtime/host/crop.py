from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .. import ground

Frame = list[float] | tuple[float, float, float, float]
PixelRegion = tuple[float, float, float, float]
_GRAPHICS_FAILURES = (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError)


class Graphics(Protocol):
    def image_width(self, image: object) -> int:
        """The width of an image in pixels."""
        ...

    def crop_image(self, image: object, region: PixelRegion) -> object | None:
        """Crop an image to a rectangle in its pixel coordinates."""
        ...


@dataclass(frozen=True)
class CroppedImage:
    image: object
    frame: list[float]
    region: PixelRegion


class _QuartzGraphics:
    def image_width(self, image: object) -> int:
        import Quartz
        return int(Quartz.CGImageGetWidth(image))

    def crop_image(self, image: object, region: PixelRegion) -> object | None:
        import Quartz
        return Quartz.CGImageCreateWithImageInRect(image, Quartz.CGRectMake(*region))


def clipped_frame(frame: Frame, window_frame: Frame) -> list[float] | None:
    """The part of a frame inside a window frame, in global points; None when invalid or empty."""
    if not ground.is_frame(frame) or not ground.is_frame(window_frame):
        return None

    left = max(frame[0], window_frame[0])
    top = max(frame[1], window_frame[1])
    right = min(frame[0] + frame[2], window_frame[0] + window_frame[2])
    bottom = min(frame[1] + frame[3], window_frame[1] + window_frame[3])
    if right <= left or bottom <= top:
        return None

    if (left, top, right, bottom) == (frame[0], frame[1], frame[0] + frame[2], frame[1] + frame[3]):
        return [frame[0], frame[1], frame[2], frame[3]]

    return [left, top, right - left, bottom - top]


def pixel_region(frame: Frame, window_frame: Frame, image_width: int) -> PixelRegion | None:
    """The pixel rectangle of a frame in a window image, in the image's pixel coordinates."""
    if not ground.is_finite(image_width) or image_width <= 0:
        return None

    clipped = clipped_frame(frame, window_frame)
    if clipped is None:
        return None

    scale = image_width / window_frame[2]
    return ((clipped[0] - window_frame[0]) * scale,
            (clipped[1] - window_frame[1]) * scale,
            clipped[2] * scale,
            clipped[3] * scale)


def crop_in_points(image: object, window_frame: Frame, frame: Frame,
                   graphics: Graphics | None = None) -> CroppedImage | None:
    """Crop a window image to a frame in global points, clipped to the window frame."""
    if image is None:
        return None

    active = graphics if graphics is not None else _QuartzGraphics()
    clipped = clipped_frame(frame, window_frame)
    if clipped is None:
        return None

    width = active.image_width(image)
    region = pixel_region(clipped, window_frame, width)
    if region is None:
        return None

    part = active.crop_image(image, region)
    if part is None:
        return None

    return CroppedImage(part, clipped, region)


def crop_pixels(image: object, box: tuple[int, int, int, int],
                graphics: Graphics | None = None) -> object | None:
    """Crop a native image to a rectangle in its own pixel coordinates."""
    if image is None or not _is_pixel_box(box):
        return None

    left, top, right, bottom = box
    region = (float(left), float(top), float(right - left), float(bottom - top))
    resolved_graphics = graphics if graphics is not None else _QuartzGraphics()
    try:
        return resolved_graphics.crop_image(image, region)
    except _GRAPHICS_FAILURES:
        return None


def _is_pixel_box(box: object) -> bool:
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        return False

    if not all(type(coordinate) is int for coordinate in box):
        return False

    left, top, right, bottom = box
    return left >= 0 and top >= 0 and right > left and bottom > top


def blank_image(width: int, height: int) -> object | None:
    """A blank RGB image for warming the recognizer before a real read."""
    import Quartz
    space = Quartz.CGColorSpaceCreateDeviceRGB()
    context = Quartz.CGBitmapContextCreate(None, width, height, 8, width * 4, space,
                                           Quartz.kCGImageAlphaNoneSkipLast)
    if context is None:
        return None

    return Quartz.CGBitmapContextCreateImage(context)
