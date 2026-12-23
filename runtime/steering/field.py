from __future__ import annotations

import numpy

from .limits import LEAST_LEVELS_APART
from .schema import Point, Way

COLOR_STEP = 16                      # levels that count as one color when the commonest is looked for

Box = tuple[float, float, float, float]      # left, top, right, bottom


class Ground:
    def __init__(self, color: numpy.ndarray) -> None:
        """What a mover goes over, which is of one color or of some that are close: all else is in its way."""
        self.color = color

    def covers(self, picture: numpy.ndarray) -> numpy.ndarray:
        """Where a picture shows something drawn over the ground."""
        return differs(picture, self.color)


def commonest(picture: numpy.ndarray) -> numpy.ndarray:
    """The color there is most of in a picture."""
    pixels = picture.reshape(-1, 3)
    kinds, counts = numpy.unique(pixels // COLOR_STEP, axis=0, return_counts=True)
    chosen = pixels[(pixels // COLOR_STEP == kinds[counts.argmax()]).all(axis=1)]

    return numpy.median(chosen, axis=0).astype(numpy.int16)


def differs(one: numpy.ndarray, other: numpy.ndarray) -> numpy.ndarray:
    """Where two pictures, or a picture and a color, are not the same."""
    apart = numpy.zeros(one.shape[:2], bool)
    for channel in range(one.shape[2]):         # one channel after another is several times faster than all at once
        apart |= numpy.abs(one[..., channel] - other[..., channel]) >= LEAST_LEVELS_APART

    return apart


def cut(picture: numpy.ndarray, box: Box) -> numpy.ndarray:
    """The part of a picture inside a box."""
    left, top, right, bottom = (max(0, round(side)) for side in box)

    return picture[top:bottom, left:right]


def around(place: Point, half_width: float, half_height: float) -> Box:
    """The box around a point."""
    return place[0] - half_width, place[1] - half_height, place[0] + half_width, place[1] + half_height


class Walls:
    def __init__(self, blocked: numpy.ndarray) -> None:
        """Tell fast whether anything stands in a box."""
        self.height, self.width = blocked.shape
        self._sums = numpy.zeros((self.height + 1, self.width + 1), numpy.int32)
        self._sums[1:, 1:] = blocked.cumsum(axis=0, dtype=numpy.int32).cumsum(axis=1)

    def stand_in(self, box: Box) -> bool:
        """Whether something stands in a box; what is outside of the picture is all wall."""
        left, top, right, bottom = round(box[0]), round(box[1]), round(box[2]), round(box[3])
        if left < 0 or top < 0 or right > self.width or bottom > self.height:
            return True

        sums = self._sums.item

        return sums(bottom, right) - sums(top, right) - sums(bottom, left) + sums(top, left) > 0

    def stand_between(self, begins: Point, way: Way, distance: float, reach: float) -> bool:
        """Whether something stands in the way of a body, this far to each side, that goes on from a place."""
        skipped = min(reach + 1.0, distance)
        (x, y), (right, down) = begins, way
        near = x + right * skipped, y + down * skipped
        far = x + right * (distance + reach), y + down * (distance + reach)
        half_width, half_height = abs(down) * reach, abs(right) * reach

        return self.stand_in((min(near[0], far[0]) - half_width, min(near[1], far[1]) - half_height,
                              max(near[0], far[0]) + half_width, max(near[1], far[1]) + half_height))
