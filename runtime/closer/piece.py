from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..perception.schema import Region
from .region import within

if TYPE_CHECKING:
    from PIL import Image

    from ..snapshot import Element

MOST_TIMES_LARGER = 4.0
FEWEST_TIMES_LARGER = 1.2     # with less than this it shows nothing that the picture above it does not
HIGHEST_IN_PIXELS = 800
Points = tuple[int, int, int, int]     # x, y, width and height, from the corner of the picture


@dataclass(frozen=True, eq=False)
class Piece:
    """A part of a picture, enlarged from the capture and not from the picture, which has one pixel a point."""

    part: Points
    scale: float
    image: Image.Image = field(repr=False)

    def place_of(self, x: float, y: float) -> tuple[int, int] | None:
        """The point of the picture that a pixel of the piece shows, or None for one outside it."""
        if not (0 <= x < self.image.width and 0 <= y < self.image.height):
            return None

        return round(self.part[0] + x / self.scale), round(self.part[1] + y / self.scale)


def cut(whole: object, window_frame: list[float], shown: Element, region: Region) -> Piece | None:
    """The part of a capture that a region covers, as large as fits under the picture, or None when that shows no more.

    Args:
        whole: The capture of the window, in all its pixels.
        window_frame: The window on the screen, in points.
        shown: The element that the picture shows.
        region: The place asked for, in points of the screen.
    """
    from .. import rulers

    part = within(region, shown.frame)
    scale = _scale_of(part, shown.frame[2]) if part is not None else 0.0
    if scale < FEWEST_TIMES_LARGER:
        return None

    image = _enlarged(whole, window_frame, (shown.frame[0] + part[0], shown.frame[1] + part[1], *part[2:]), scale)
    rulers.draw_part_rulers(image, part[:2], scale)

    return Piece(part, scale, image)


def _scale_of(part: Points, widest: float) -> float:
    """How many pixels each point takes: as many as fit in the width of the picture and in the height for a piece."""
    return min(MOST_TIMES_LARGER, widest / part[2], HIGHEST_IN_PIXELS / part[3])


def _enlarged(whole: object, window_frame: list[float], region: Region, scale: float) -> Image.Image:
    """Cut a region at some pixels a point: a window with that many times its points, cut at one pixel each."""
    from ..pictureencoding import part_of_image
    from ..snapshot import Element

    larger = Element(0, "", "", "", frame=[side * scale for side in region])

    return part_of_image(whole, [side * scale for side in window_frame], larger)
