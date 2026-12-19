from __future__ import annotations

from typing import Protocol


class PixelGraphics(Protocol):
    def crop_in_points(self, image: object, window_frame: list[float],
                       element_frame: list[float]) -> object | None: ...

    def as_rgb_image(self, image: object) -> object: ...


class PictureBuilder:
    def __init__(self, graphics: PixelGraphics):
        self._graphics = graphics

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """Crop and scale a Core Graphics window image to points without a PNG round trip."""
        try:
            width, height = size
            element_frame = [frame[0], frame[1], float(width), float(height)]

            cropped = self._graphics.crop_in_points(image, frame, element_frame)
            if cropped is None:
                return None

            picture = self._graphics.as_rgb_image(cropped)
            return picture if picture.mode == "RGB" else picture.convert("RGB")
        except (AttributeError, ImportError, IndexError, OSError, RuntimeError, TypeError, ValueError):
            return None


def pointer_picture(image: object, frame: list[float], size: tuple[int, int]) -> object | None:
    """Crop and scale a Core Graphics window image to points without a PNG round trip."""
    from .. import pixels

    return PictureBuilder(pixels).pointer_picture(image, frame, size)
