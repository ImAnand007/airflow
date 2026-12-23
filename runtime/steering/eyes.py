from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy

from .field import Box
from .limits import POINTS_A_PIXEL
from .schema import Look, Point

if TYPE_CHECKING:
    from ..perception.schema import Region
    from ..picturescreen import PictureScreen


CAPTURE_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)     # a window that goes away while it is drawn


@dataclass(frozen=True)
class Eyes:
    screen: PictureScreen
    number: int                      # of the window, which was verified before
    frame: Region                    # of the window, in points of the screen
    clock: Callable[[], float]

    @property
    def size(self) -> tuple[int, int]:
        """How large a look is, in pixels."""
        return max(1, round(self.frame[2] / POINTS_A_PIXEL)), max(1, round(self.frame[3] / POINTS_A_PIXEL))

    def look(self) -> Look | None:
        """The window as it is now, or None when it cannot be captured."""
        began = self.clock()
        try:
            captured = self.screen.capture_part(self.number, self.frame)
            taken = self.clock()
            picture = (captured.pixels.pointer_fitted_picture(captured.image, list(self.frame), self.size)
                       if captured is not None else None)
        except CAPTURE_ERRORS:
            return None

        if picture is None or picture.size != self.size:
            return None

        return Look((began + taken) / 2, numpy.asarray(picture.convert("RGB"), dtype=numpy.int16))

    def pixel_of(self, place: Point) -> Point:
        """Where a point of the screen is in a look."""
        (left, top, width, height), (columns, rows) = self.frame, self.size

        return (place[0] - left) * columns / width, (place[1] - top) * rows / height

    def place_of(self, pixel: Point) -> Point:
        """Where a pixel of a look is on the screen."""
        (left, top, width, height), (columns, rows) = self.frame, self.size

        return left + pixel[0] * width / columns, top + pixel[1] * height / rows

    def box_of(self, frame: Region) -> Box:
        """The box of a part of the screen in a look, inside the window."""
        (left, top), (right, bottom) = (self.pixel_of(frame[:2]),
                                        self.pixel_of((frame[0] + frame[2], frame[1] + frame[3])))
        columns, rows = self.size

        return max(0.0, left), max(0.0, top), min(float(columns), right), min(float(rows), bottom)
