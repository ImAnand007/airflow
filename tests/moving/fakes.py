from __future__ import annotations

from PIL import Image, ImageDraw

from runtime.clickmark import PictureGeometry
from runtime.frames.encode import grayscale_thumbnail
from runtime.perception.schema import View
from runtime.pictureencoding import Picture, encode_jpeg_data_url


class Clock:
    """A clock that only the waits move."""

    def __init__(self) -> None:
        self.now = 100.0
        self.pumped: list[float] = []

    def __call__(self) -> float:
        return self.now

    def pump(self, seconds: float) -> None:
        self.pumped.append(seconds)
        self.now += seconds


WINDOW_IN_POINTS = (1324, 868)
VIEW_EDGE = 320


def scene(*boxes: tuple[float, float, float, float]) -> Image.Image:
    """A dark window, in points, with these boxes drawn on it (x, y, width, height)."""
    image = Image.new("RGB", WINDOW_IN_POINTS, (0, 0, 0))
    pen = ImageDraw.Draw(image)
    for x, y, width, height in boxes:
        pen.rectangle((x, y, x + width, y + height), fill=(255, 40, 40))

    return image


def view(image: Image.Image, at: float) -> View:
    """What the watch of a window keeps of one of its pictures."""
    frame = (0.0, 0.0, float(image.width), float(image.height))

    return View(42, frame, grayscale_thumbnail(image, VIEW_EDGE, at))


def picture_of(image: Image.Image, at: float) -> Picture:
    """A picture of a whole window, taken at this moment."""
    frame = (0.0, 0.0, float(image.width), float(image.height))

    return Picture(encode_jpeg_data_url(image), 1, image.width, image.height, 1.0,
                   geometry=PictureGeometry(frame, frame, 1.0), observation=view(image, at))
