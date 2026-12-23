from __future__ import annotations

from dataclasses import dataclass, replace

import numpy

from ..moving.blobs import Blob, blob_in, blobs_of, grown
from ..steering.field import around, commonest, cut
from ..steering.schema import Point
from .limits import (HALF_BOXES_IN_PIXELS, LARGEST_SHARE_OF_ITS_SIZE, LARGEST_SHARE_OF_THE_BOX, LEAST_FILLED,
                     LEAST_LEVELS_APART, LEAST_SHARE_OF_ITS_COLOR, MOST_FILLED_APART, MOST_LEVELS_ASIDE,
                     MOST_LEVELS_OF_ONE_COLOR, MOST_SHARE_OF_ITS_COLOR, MOST_STRETCHED, NAMED_WITHIN_IN_PIXELS,
                     SMALLEST_SHARE_OF_ITS_SIZE, SMALLEST_THING_IN_PIXELS)
from .pieces import boxes_of

HUNDRED = 100.0
EDGES_IN_PIXELS = 3.0                # that the box of a piece may be larger than the thing in it


@dataclass(frozen=True, eq=False)
class Likeness:
    color: numpy.ndarray
    ground: numpy.ndarray            # the color behind it
    size: Point
    filled: float                    # how much of its box it covers

    def is_like(self, other: Likeness) -> bool:
        """Whether two examples are of one color."""
        return bool(numpy.abs(self.color - other.color).max() <= MOST_LEVELS_OF_ONE_COLOR)

    def things_in(self, colors: numpy.ndarray) -> list[Blob]:
        """What looks like it in a look, at any place: of its color, about its size and its shape."""
        width, height = self.size
        least = width * SMALLEST_SHARE_OF_ITS_SIZE, height * SMALLEST_SHARE_OF_ITS_SIZE
        most = (width * LARGEST_SHARE_OF_ITS_SIZE + EDGES_IN_PIXELS,
                height * LARGEST_SHARE_OF_ITS_SIZE + EDGES_IN_PIXELS)
        found = [blob for blob in self._of_its_color(colors, least, most) if self._has_its_shape(blob)]

        return [blob for blob in found if not any(_is_inside(blob, other) for other in found if other is not blob)]

    def measured_in(self, colors: numpy.ndarray) -> Likeness:
        """The same example with the size and the shape of what is of its color alone, which is what a look is read for.

        A thing of several colors differs from what is behind it as a whole, and its color covers a part of it.
        """
        smallest, height, width = SMALLEST_THING_IN_PIXELS, *colors.shape[:2]
        pieces = self._of_its_color(colors, (smallest, smallest), (width, height))
        largest = max(pieces, key=lambda blob: blob.area, default=None)

        return replace(self, size=size_of(largest), filled=_filled(largest)) if largest is not None else self

    def _of_its_color(self, colors: numpy.ndarray, least: Point, most: Point) -> list[Blob]:
        shares = self._share_of_its_color(colors)
        mask = shares >= round(HUNDRED * LEAST_SHARE_OF_ITS_COLOR)

        return [blob_in(shares, mask, box) for box in boxes_of(grown(mask), least, most)]

    def _share_of_its_color(self, colors: numpy.ndarray) -> numpy.ndarray:
        """How far each pixel is on the way from what is behind it to its color, in hundredths; 0 beside that way."""
        way = (self.color - self.ground).astype(numpy.float32)
        clearest = int(numpy.abs(way).argmax())         # one level a pixel tells most of them apart, in little time
        half_way = float(self.ground[clearest] + way[clearest] * LEAST_SHARE_OF_ITS_COLOR)
        levels = colors[:, :, clearest]
        is_near = levels >= half_way if way[clearest] > 0 else levels <= half_way
        is_whole = _is_of(self.color, colors)           # often most of a page, and it needs no more arithmetic
        told = is_whole * numpy.int16(HUNDRED)
        rows, columns = numpy.nonzero(is_near & ~is_whole)

        apart = (colors[rows, columns] - self.ground).astype(numpy.float32)
        shares = apart @ (way / float(way @ way))
        aside = numpy.abs(apart - shares[:, None] * way).max(axis=1)
        is_far_enough = (shares >= LEAST_SHARE_OF_ITS_COLOR) & (shares <= MOST_SHARE_OF_ITS_COLOR)
        is_of_it = is_far_enough & (aside <= MOST_LEVELS_ASIDE)
        told[rows, columns] = numpy.where(is_of_it, numpy.minimum(shares, 1.0) * HUNDRED, 0)

        return told

    def _has_its_shape(self, blob: Blob) -> bool:
        width, height = size_of(blob)
        if min(width, height) < SMALLEST_THING_IN_PIXELS:
            return False

        across, down = width / self.size[0], height / self.size[1]
        smallest, largest = min(across, down), max(across, down)
        is_of_its_size = SMALLEST_SHARE_OF_ITS_SIZE <= smallest and largest <= LARGEST_SHARE_OF_ITS_SIZE

        return (is_of_its_size and largest / smallest <= MOST_STRETCHED
                and abs(_filled(blob) - self.filled) <= MOST_FILLED_APART)


def likeness_at(colors: numpy.ndarray, place: Point) -> Likeness | None:
    """How the thing at a point of a look is drawn, or the one right next to it; None when nothing stands out there."""
    found = (_likeness_in(colors, place, half) for half in HALF_BOXES_IN_PIXELS)

    return next((likeness for likeness in found if likeness is not None), None)


def _likeness_in(colors: numpy.ndarray, place: Point, half: float) -> Likeness | None:
    box = around(place, half, half)
    part = cut(colors, box)
    if not part.size:
        return None

    ground, named = commonest(part), (place[0] - max(0, round(box[0])), place[1] - max(0, round(box[1])))
    difference = numpy.abs(part - ground).max(axis=2)
    near = [blob for blob in blobs_of(difference, LEAST_LEVELS_APART)
            if _is_a_thing(blob, 2 * half) and _away(blob, named) <= NAMED_WITHIN_IN_PIXELS]
    near = [blob for blob in near if not _only_frames(blob, near)]
    if not near:
        return None

    thing = min(near, key=lambda blob: (_away(blob, named), -blob.area))
    inside = cut(part, (thing.left, thing.top, thing.right, thing.bottom))
    drawn = inside[numpy.abs(inside - ground).max(axis=2) >= LEAST_LEVELS_APART]

    return Likeness(commonest(drawn[None]), ground, size_of(thing), _filled(thing)).measured_in(inside)


def size_of(blob: Blob) -> Point:
    """How wide and how high something is."""
    return blob.right - blob.left, blob.bottom - blob.top


def _is_of(color: numpy.ndarray, colors: numpy.ndarray) -> numpy.ndarray:
    """Where a look has exactly a color."""
    first, second, third = (colors[:, :, level] == color[level] for level in range(3))

    return first & second & third


def _is_a_thing(blob: Blob, side: float) -> bool:
    """Whether something in a box of this side is a thing of its own, and not a part of the ground."""
    return SMALLEST_THING_IN_PIXELS <= min(size_of(blob)) and max(size_of(blob)) <= LARGEST_SHARE_OF_THE_BOX * side


def _only_frames(blob: Blob, others: list[Blob]) -> bool:
    """Whether something is a thin line around another thing, as the edge of the panel it comes up in."""
    return _filled(blob) < LEAST_FILLED and any(_is_inside(other, blob) for other in others if other is not blob)


def _filled(blob: Blob) -> float:
    width, height = size_of(blob)

    return min(1.0, blob.area / max(width * height, 1.0))


def _away(blob: Blob, place: Point) -> float:
    """How far a place is from the box of something, 0 inside it."""
    return max(blob.left - place[0], place[0] - blob.right, blob.top - place[1], place[1] - blob.bottom, 0.0)


def _is_inside(blob: Blob, other: Blob) -> bool:
    return (other.left <= blob.left and other.top <= blob.top and blob.right <= other.right
            and blob.bottom <= other.bottom and other.area > blob.area)
