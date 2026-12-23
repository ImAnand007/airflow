from __future__ import annotations

from dataclasses import dataclass
from math import cos, dist, pi, sin

import numpy

from ..moving.blobs import blobs_of
from ..steering.field import cut, differs
from ..steering.schema import Look, Point
from .limits import (LARGEST_RADIUS_IN_PIXELS, LEAST_COLOR, LEAST_EDGE_LEVELS, LEAST_ROUND, LEAST_ROUND_IN_THE_MIDDLE,
                     MIDDLE_WITHIN_IN_PIXELS, MOST_COLORS_APART, MOST_DISCS, SMALLEST_RADIUS_IN_PIXELS)

PLACES_AROUND = 24
RADIUS_STEP = 0.5
NEARLY_AS_STRONG = 0.95
NEAR_IN_PIXELS = 3
WHOLE_LEVEL = 255
LEAST_CHANGE_IN_PIXELS = 6
INSIDE = 0.6                         # of the radius, where its color is read
APART_IN_RADII = 1.6                 # two that are closer are one, seen twice


@dataclass(frozen=True)
class Disc:
    middle: Point                    # in pixels of a look
    radius: float
    color: tuple[float, float, float]     # which way it is from gray, the strongest level 1 and the weakest 0
    outline: float = 0.0             # how strong its edge is
    vividness: float = 0.0           # how far its color is from gray, from 0 to 1

    def is_like(self, other: Disc) -> bool:
        """Whether both have the same color, one of them maybe paler."""
        return max(abs(one - two) for one, two in zip(self.color, other.color, strict=True)) <= MOST_COLORS_APART


def disc_that_changed(before: Look, now: Look, point: Point) -> Disc | None:
    """The round thing with the clearest outline in the middle of what changed between two looks, nearest to a point."""
    changed = differs(before.colors, now.colors).astype(numpy.int16) * WHOLE_LEVEL
    things = [blob for blob in blobs_of(changed, WHOLE_LEVEL) if blob.area >= LEAST_CHANGE_IN_PIXELS]
    if not things:
        return None

    nearest = min(things, key=lambda blob: dist(blob.center, point))
    around = [blob for blob in things if dist(blob.center, nearest.center) <= 2 * LARGEST_RADIUS_IN_PIXELS]     # its ends
    left, top = min(blob.left for blob in around), min(blob.top for blob in around)
    right, bottom = max(blob.right for blob in around), max(blob.bottom for blob in around)

    return disc_at(before, ((left + right) / 2, (top + bottom) / 2), max(right - left, bottom - top) / 2)


def disc_at(look: Look, point: Point, within: float = MIDDLE_WITHIN_IN_PIXELS) -> Disc | None:
    """The round thing with its middle within some pixels of a point; None when what is drawn there is not round."""
    reach = LARGEST_RADIUS_IN_PIXELS + within + 2
    left, top = max(0, int(point[0] - reach)), max(0, int(point[1] - reach))
    part = cut(look.colors, (left, top, point[0] + reach, point[1] + reach))
    if not part.size:
        return None

    across, down = _edges(part)
    best = (0.0, 0.0, (0.0, 0.0))
    rows, columns = numpy.ogrid[:part.shape[0], :part.shape[1]]
    is_near = numpy.hypot(columns + left + 0.5 - point[0], rows + top + 0.5 - point[1]) <= within
    for radius in numpy.arange(SMALLEST_RADIUS_IN_PIXELS, LARGEST_RADIUS_IN_PIXELS, RADIUS_STEP):
        shares, strengths = _roundness(across, down, radius)
        merit = numpy.where(is_near & (shares >= LEAST_ROUND_IN_THE_MIDDLE), strengths, 0.0)
        strongest = float(merit.max())
        if strongest > best[0]:
            down_at, across_at = numpy.nonzero(merit >= NEARLY_AS_STRONG * strongest)
            best = strongest, float(radius), (left + float(across_at.mean()) + 0.5, top + float(down_at.mean()) + 0.5)
    strength, radius, middle = best

    return Disc(middle, radius, color_at(look, middle, radius) or (0.0, 0.0, 0.0)) if strength else None


def discs_in(look: Look, radius: float) -> list[Disc]:
    """The round things of a size that have a color, the ones with the clearest outline first where two overlap."""
    shares, strengths = _roundness(*_edges(look.colors), radius)
    merit = numpy.where(shares >= LEAST_ROUND, strengths, 0.0)
    found: list[Disc] = []
    reach = round(APART_IN_RADII * radius)
    for _ in range(MOST_DISCS):
        row, column = numpy.unravel_index(int(merit.argmax()), merit.shape)
        if not merit[row, column]:
            break
        middle = _middle_of_the_best(merit, int(row), int(column))
        outline, painted = float(merit[row, column]), _painted_at(look, middle, radius)
        size = reach if painted is not None else 1
        merit[max(0, row - size):row + size + 1, max(0, column - size):column + size + 1] = 0.0
        found += [Disc(middle, radius, painted[0], outline, painted[1])] if painted is not None else []

    return found


def _middle_of_the_best(merit: numpy.ndarray, row: int, column: int) -> Point:
    """The middle of the pixels around one that are nearly as good a middle as it is."""
    top, left = max(0, row - NEAR_IN_PIXELS), max(0, column - NEAR_IN_PIXELS)
    part = merit[top:row + NEAR_IN_PIXELS + 1, left:column + NEAR_IN_PIXELS + 1]
    rows, columns = numpy.nonzero(part >= NEARLY_AS_STRONG * merit[row, column])

    return left + float(columns.mean()) + 0.5, top + float(rows.mean()) + 0.5


def color_at(look: Look, middle: Point, radius: float) -> tuple[float, float, float] | None:
    """The color of what is drawn around a point, as which way it is from gray; None when it has none."""
    painted = _painted_at(look, middle, radius)

    return painted[0] if painted is not None else None


def _painted_at(look: Look, middle: Point, radius: float) -> tuple[tuple[float, float, float], float] | None:
    """The color around a point and how far it is from gray."""
    reach = INSIDE * radius
    part = cut(look.colors, (middle[0] - reach, middle[1] - reach, middle[0] + reach, middle[1] + reach))
    if not part.size:
        return None

    pixels = part.reshape(-1, 3)
    ranges = pixels.max(axis=1) - pixels.min(axis=1)
    level = numpy.median(pixels[ranges >= numpy.median(ranges)], axis=0).astype(float)      # a shine on it has no color
    range_of_levels = float(level.max() - level.min())
    if range_of_levels < LEAST_COLOR * max(1.0, float(level.max())):
        return None

    way = tuple(float(each) for each in (level - level.min()) / range_of_levels)

    return way, range_of_levels / max(1.0, float(level.max()))


def apart_in_radii(one: Disc, other: Disc) -> float:
    """How far apart two of them are, counted in radii: two that touch are two radii apart."""
    return dist(one.middle, other.middle) / one.radius


def _edges(colors: numpy.ndarray) -> tuple[numpy.ndarray, numpy.ndarray]:
    """How much the levels change across and down at each pixel, in the color in which they do it most."""
    levels = colors.astype(numpy.float32)
    across, down = numpy.zeros(levels.shape[:2], numpy.float32), numpy.zeros(levels.shape[:2], numpy.float32)
    across[:, 1:-1] = _strongest(levels[:, 2:] - levels[:, :-2])
    down[1:-1] = _strongest(levels[2:] - levels[:-2])

    return across, down


def _strongest(steps: numpy.ndarray) -> numpy.ndarray:
    chosen = numpy.abs(steps).argmax(axis=2)

    return numpy.take_along_axis(steps, chosen[..., None], axis=2)[..., 0]


def _roundness(across: numpy.ndarray, down: numpy.ndarray, radius: float) -> tuple[numpy.ndarray, numpy.ndarray]:
    """For each pixel as the middle of a circle: on how much of it there is an edge, and how strong that is."""
    shares, strengths = numpy.zeros(across.shape, numpy.float32), numpy.zeros(across.shape, numpy.float32)
    for number in range(PLACES_AROUND):
        angle = 2 * pi * number / PLACES_AROUND
        outward = numpy.abs(across * cos(angle) + down * sin(angle))
        edge = numpy.maximum(_moved(outward, round(radius * cos(angle)), round(radius * sin(angle))),
                             _moved(outward, round((radius + 1) * cos(angle)), round((radius + 1) * sin(angle))))
        shares += edge >= LEAST_EDGE_LEVELS
        strengths += numpy.minimum(edge, 4 * LEAST_EDGE_LEVELS)

    return shares / PLACES_AROUND, strengths / PLACES_AROUND


def _moved(levels: numpy.ndarray, right: int, below: int) -> numpy.ndarray:
    """What is so far to the right of each pixel and below it."""
    rows, columns = levels.shape
    moved = numpy.zeros_like(levels)
    top, left = max(0, -below), max(0, -right)
    bottom, end = min(rows, rows - below), min(columns, columns - right)
    if bottom > top and end > left:
        moved[top:bottom, left:end] = levels[top + below:bottom + below, left + right:end + right]

    return moved
