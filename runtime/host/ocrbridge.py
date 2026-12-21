from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from . import crop

if TYPE_CHECKING:
    from PIL import Image

PixelBox = tuple[int, int, int, int]
_FAILURES = (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError)


class OcrGraphics(Protocol):
    def size(self, image: object) -> tuple[int, int] | None:
        """The pixel width and height of a native image."""
        ...

    def to_picture(self, image: object) -> Image.Image | None:
        """A native image as an RGB Pillow picture without encoding it."""
        ...

    def crop(self, image: object, box: PixelBox) -> object | None:
        """Crop a native image handle to a pixel rectangle."""
        ...


class QuartzOcrGraphics:
    def __init__(self, quartz: object | None = None) -> None:
        self._quartz = quartz

    def size(self, image: object) -> tuple[int, int] | None:
        """The pixel width and height of a native image."""
        try:
            quartz = self._module()
            width = int(quartz.CGImageGetWidth(image))
            height = int(quartz.CGImageGetHeight(image))
        except _FAILURES:
            return None

        if width < 1 or height < 1:
            return None

        return width, height

    def to_picture(self, image: object) -> Image.Image | None:
        """Draw a native image as an RGB Pillow picture without encoding it."""
        size = self.size(image)
        if size is None:
            return None

        try:
            from .. import pixels
            return pixels.draw_window_picture(image, size, self._module())
        except _FAILURES:
            return None

    def crop(self, image: object, box: PixelBox) -> object | None:
        """Crop a native image handle to a pixel rectangle."""
        return crop.crop_pixels(image, box, self)

    def image_width(self, image: object) -> int:
        """The width of a native image in pixels."""
        size = self.size(image)
        if size is None:
            raise ValueError("the native image size is unknown")

        return size[0]

    def crop_image(self, image: object, region: tuple[float, float, float, float]) -> object | None:
        """Crop a native image to a rectangle in its pixel coordinates."""
        try:
            quartz = self._module()
            return quartz.CGImageCreateWithImageInRect(image, quartz.CGRectMake(*region))
        except _FAILURES:
            return None

    def _module(self) -> object:
        if self._quartz is not None:
            return self._quartz

        import Quartz
        return Quartz


_DEFAULT = QuartzOcrGraphics()


def default_graphics() -> OcrGraphics:
    """The native graphics adapter used for local incremental OCR."""
    return _DEFAULT
