from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import atan2, cos, degrees, hypot, radians, sin

import numpy

from ..steering.schema import Look, Point
from .limits import (FEWEST_POSES, LARGEST_REACH_IN_PIXELS, LARGEST_SPREAD_IN_PIXELS, LEAST_LEVELS_APART,
                     SEEN_WITHIN_IN_PIXELS, SHARE_OF_THE_TIP, SHORTEST_POINTER_IN_PIXELS, WIDEST_GAP_IN_PIXELS)

HEADING_STEP = 2                     # degrees
MOST_FITS = 12
TIMES_MEASURED = 3
LENGTHS_ALIKE = 0.3                  # how much shorter it may look where what is behind it has its color
AROUND_IN_DEGREES = 12.0             # to each side of its heading, where its pixels are
HEADINGS = numpy.radians(numpy.arange(0, 360, HEADING_STEP))


@dataclass(frozen=True)
class Hub:
    """The point that something turns around, and how much around it says nothing of where it points."""

    middle: Point
    radius: float
    within: float                    # how far from it the exact point may be


@dataclass(frozen=True, eq=False)
class Dial:
    """Something that turns around a point: how far its tip is from that, and what is behind it."""

    hub: Hub
    behind: numpy.ndarray            # row by row, what is there when it points somewhere else
    length: float = 0.0              # from the edge of the hub to its tip, in pixels
    spread: float = 0.0              # of how far its tip was from the middle, from one look to another

    @property
    def middle(self) -> Point:
        return self.hub.middle

    def heading_in(self, look: Look) -> float | None:
        """Which way it points in a look, from straight up and to the right; None when it is not seen."""
        end = _end_in(look, self)

        return heading_to(self.middle, end) if end is not None else None


def heading_to(middle: Point, point: Point) -> float:
    """The heading of a point from another one: straight up is 0, right is 90 and left is -90."""
    return degrees(atan2(point[0] - middle[0], middle[1] - point[1]))


def between(angle: float) -> float:
    """The same angle, from -180 to 180."""
    return (angle + 180.0) % 360.0 - 180.0


def dial_in(looks: Sequence[Look], hub: Hub) -> Dial | None:
    """What turns around a hub in some looks, each with it at another heading; None when nothing does.

    What is there in most of the looks is what is behind it. It is what goes on without a gap from the hub outward, which
    tells it from all else that changes around it, and its tips lie around the exact middle.
    """
    if len(looks) < FEWEST_POSES:
        return None

    dial = Dial(hub, numpy.median(numpy.stack([look.colors for look in looks]), axis=0).astype(numpy.int16))
    lengths = [float(_lengths(look, dial).max()) for look in looks]
    if min(lengths) < SHORTEST_POINTER_IN_PIXELS:
        return None

    dial = replace(dial, length=float(numpy.median(lengths)))
    for _ in range(TIMES_MEASURED):
        ends = [end for look in looks if (end := _end_in(look, dial)) is not None]
        if len(ends) < FEWEST_POSES:
            return None
        dial = replace(dial, hub=replace(hub, middle=_middle_of(numpy.array(ends), hub)))
    away = [hypot(end[0] - dial.middle[0], end[1] - dial.middle[1]) for end in ends]
    spread = max(away) - min(away)

    return replace(dial, spread=spread) if spread <= LARGEST_SPREAD_IN_PIXELS else None


def _lengths(look: Look, dial: Dial) -> numpy.ndarray:
    """For each heading, how far something that is not always there goes on from the hub without a gap."""
    away = numpy.arange(dial.hub.radius, LARGEST_REACH_IN_PIXELS / 2, 1.0)
    across = dial.middle[0] + numpy.outer(numpy.sin(HEADINGS), away)
    down = dial.middle[1] - numpy.outer(numpy.cos(HEADINGS), away)
    height, width = dial.behind.shape[:2]
    is_inside = (across >= 0) & (across < width) & (down >= 0) & (down < height)
    places = numpy.clip(down, 0, height - 1).astype(int), numpy.clip(across, 0, width - 1).astype(int)
    shown = (numpy.abs(look.colors[places] - dial.behind[places]).max(axis=2) >= LEAST_LEVELS_APART) & is_inside
    last, lengths = numpy.zeros(len(HEADINGS)), numpy.zeros(len(HEADINGS))
    for number in range(len(away)):
        goes_on = shown[:, number] & (number - last <= WIDEST_GAP_IN_PIXELS)
        last = numpy.where(goes_on, number, last)
        lengths = numpy.where(goes_on, number + 1.0, lengths)

    return lengths


def _end_in(look: Look, dial: Dial) -> Point | None:
    """Where its tip is in a look: the middle of the furthest part of what goes out from the hub."""
    lengths = _lengths(look, dial)
    lengths = numpy.where(lengths <= dial.length * (1 + LENGTHS_ALIKE), lengths, 0.0)     # more is something drawn over it
    longest = float(lengths.max())
    if longest < dial.length * (1 - LENGTHS_ALIKE):
        return None

    heading = float(HEADINGS[int(lengths.argmax())])
    reach = dial.hub.radius + longest
    (x, y), size = dial.middle, int(reach) + 2
    left, top = max(0, int(x) - size), max(0, int(y) - size)
    part = numpy.s_[top:int(y) + size + 1, left:int(x) + size + 1]
    rows, columns = numpy.nonzero(numpy.abs(look.colors[part] - dial.behind[part]).max(axis=2) >= LEAST_LEVELS_APART)
    ways = numpy.stack((columns + left + 0.5 - x, rows + top + 0.5 - y), axis=1)
    far = numpy.hypot(ways[:, 0], ways[:, 1])
    is_along = ways @ numpy.array((sin(heading), -cos(heading))) >= far * cos(radians(AROUND_IN_DEGREES))
    end = ways[is_along & (far >= SHARE_OF_THE_TIP * reach) & (far <= reach + 1)]

    return (x + float(end[:, 0].mean()), y + float(end[:, 1].mean())) if len(end) else None


def _middle_of(ends: numpy.ndarray, hub: Hub) -> Point:
    """The middle of the circle the tips are on, no further from the point that was given than they tell."""
    given = numpy.array(hub.middle, dtype=float)
    middle = given
    for _ in range(MOST_FITS):
        ways = ends - middle
        away = numpy.hypot(ways[:, 0], ways[:, 1])
        if not away.all():
            return hub.middle
        towards = ways / away[:, None]
        # Each tip is as far from the middle as the others, and the middle is near the point that was given.
        seen = (towards - towards.mean(axis=0)) / SEEN_WITHIN_IN_PIXELS
        kept = numpy.eye(2) / hub.within
        wanted = numpy.concatenate(((away - away.mean()) / SEEN_WITHIN_IN_PIXELS, (given - middle) / hub.within))
        middle = middle + numpy.linalg.lstsq(numpy.vstack((seen, kept)), wanted, rcond=None)[0]

    return float(middle[0]), float(middle[1])
