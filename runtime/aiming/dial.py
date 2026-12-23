from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import atan2, degrees, hypot

import numpy

from ..steering.field import differs
from ..steering.schema import Look, Point
from .limits import (LARGEST_REACH_IN_PIXELS, LEAST_CHANGED_OF_A_RING, LEAST_LEVELS_APART, LEAST_TIP_IN_PIXELS,
                     NAMED_WITHIN_IN_PIXELS, RING_IN_PIXELS, SEEN_WITHIN_IN_PIXELS, SHARE_OF_THE_TIP,
                     SMALLEST_REACH_IN_PIXELS, WIDEST_GAP_IN_PIXELS)

MOST_FITS = 12
TIMES_MEASURED = 3
FEWEST_TIPS = 3
LEVELS_OF_ONE_COLOR = 60
LEAST_SHARE_OF_A_TIP = 0.35
WIDEST_TIP_IN_DEGREES = 40.0
MOST_OF_ANOTHER_END = 0.6            # of the pixels of the tip: more, and it is not told which end is the tip
LARGEST_SPREAD_IN_PIXELS = 4.0       # of how far the tips are from their middle: more, and they are not of one thing


@dataclass(frozen=True, eq=False)
class Dial:
    """Something that turns around a point: how far its tip reaches, and what is behind it."""

    middle: Point
    reach: float
    behind: numpy.ndarray            # row by row, what is there when it points somewhere else
    color: numpy.ndarray             # of its tip, to tell it from what else changes around it
    size: float = 0.0                # of its tip, in pixels

    def heading_in(self, look: Look) -> float | None:
        """Which way it points in a look, from straight up and to the right; None when its tip is not seen."""
        tip = _tip_in(look, self)
        is_whole = len(tip) >= max(1.0, LEAST_SHARE_OF_A_TIP * self.size)

        return heading_to(self.middle, _middle(tip)) if is_whole else None


def heading_to(middle: Point, point: Point) -> float:
    """The heading of a point from another one: straight up is 0, right is 90 and left is -90."""
    return degrees(atan2(point[0] - middle[0], middle[1] - point[1]))


def between(angle: float) -> float:
    """The same angle, from -180 to 180."""
    return (angle + 180.0) % 360.0 - 180.0


def dial_in(looks: Sequence[Look], named: Point, within: float = NAMED_WITHIN_IN_PIXELS,
            reach: float | None = None) -> Dial | None:
    """What turns around a point in some looks, each with it at another heading; None when nothing does.

    What is there in most of the looks is what is behind its tip, and the tips lie around the exact middle.

    Args:
        looks: The looks it was seen in, at rest.
        named: The point it turns around, about.
        within: How far from that point the exact one may be.
        reach: How far its tip reaches, when that is known: by now other things may have changed around it.
    """
    behind = numpy.median(numpy.stack([look.colors for look in looks]), axis=0).astype(numpy.int16)
    reach = reach or _reach(looks, named)
    if reach < SMALLEST_REACH_IN_PIXELS:
        return None

    dial = Dial(named, reach, behind, numpy.empty(0))
    for _ in range(TIMES_MEASURED):                 # which end is the far one is told better from a better middle
        seen = [(look, tip) for look in looks if len(tip := _tip_in(look, dial))]
        if len(seen) < FEWEST_TIPS:
            return None
        tips = [_middle(tip) for _, tip in seen]
        colors = numpy.concatenate([look.colors[tip[:, 1].astype(int), tip[:, 0].astype(int)] for look, tip in seen])
        dial = Dial(_middle_of(numpy.array(tips), named, within), reach, behind, numpy.median(colors, axis=0),
                    float(numpy.median([len(tip) for _, tip in seen])))
    away = [hypot(tip[0] - dial.middle[0], tip[1] - dial.middle[1]) for tip in tips]

    return dial if max(away) - min(away) <= LARGEST_SPREAD_IN_PIXELS else None


def _reach(looks: Sequence[Look], named: Point) -> float:
    """How far from a point the drawing changes with no wide gap on the way there."""
    away = _away_from(named, looks[0].colors.shape[:2])
    changed = numpy.zeros(away.shape, dtype=bool)
    for look in looks[1:]:
        changed |= differs(look.colors, looks[0].colors)

    rings = (away / RING_IN_PIXELS).astype(int)
    most = LARGEST_REACH_IN_PIXELS // RING_IN_PIXELS
    inside = rings < most
    sizes = numpy.bincount(rings[inside], minlength=most)
    shares = numpy.bincount(rings[inside], weights=changed[inside], minlength=most) / numpy.maximum(sizes, 1)
    reach = 0.0
    for number in numpy.nonzero(shares >= LEAST_CHANGED_OF_A_RING)[0]:
        if reach and number * RING_IN_PIXELS - reach > WIDEST_GAP_IN_PIXELS:
            break
        reach = float((number + 1) * RING_IN_PIXELS)

    return reach


def _tip_in(look: Look, dial: Dial) -> numpy.ndarray:
    """The pixels at the far end of its reach that show it and are not so otherwise, each by its middle."""
    (x, y), reach = dial.middle, dial.reach
    left, top = max(0, int(x - reach)), max(0, int(y - reach))
    part = numpy.s_[top:int(y + reach) + 2, left:int(x + reach) + 2]
    shown = numpy.abs(look.colors[part] - dial.behind[part]).max(axis=2) >= LEAST_LEVELS_APART
    if len(dial.color):
        shown &= numpy.abs(look.colors[part] - dial.color).max(axis=2) <= LEVELS_OF_ONE_COLOR
    rows, columns = numpy.nonzero(shown)
    places = numpy.stack((columns + left + 0.5, rows + top + 0.5), axis=1)
    far = numpy.hypot(places[:, 0] - x, places[:, 1] - y)
    places, far = places[far <= reach], far[far <= reach]
    end = places[far >= SHARE_OF_THE_TIP * far.max()] if len(far) else places
    if len(end) < LEAST_TIP_IN_PIXELS:
        return places[:0]

    headings = numpy.degrees(numpy.arctan2(end[:, 0] - x, y - end[:, 1]))
    together = numpy.abs((headings[:, None] - headings + 180) % 360 - 180) <= WIDEST_TIP_IN_DEGREES / 2
    is_tip = together[int(together.sum(axis=1).argmax())]            # something else may change as far from the middle
    is_told = is_tip.sum() >= LEAST_TIP_IN_PIXELS and (~is_tip).sum() <= MOST_OF_ANOTHER_END * is_tip.sum()

    return end[is_tip] if is_told else places[:0]


def _middle(pixels: numpy.ndarray) -> Point:
    return float(pixels[:, 0].mean()), float(pixels[:, 1].mean())


def _middle_of(tips: numpy.ndarray, named: Point, within: float) -> Point:
    """The middle of the circle the tips are on, no further from the named point than they tell."""
    middle = numpy.array(named, dtype=float)
    for _ in range(MOST_FITS):
        ways = tips - middle
        away = numpy.hypot(ways[:, 0], ways[:, 1])
        if not away.all():
            return named
        towards = ways / away[:, None]
        # Each tip is as far from the middle as the others, and the middle is near the point that was named.
        seen = (towards - towards.mean(axis=0)) / SEEN_WITHIN_IN_PIXELS
        kept = numpy.eye(2) / within
        wanted = numpy.concatenate(((away - away.mean()) / SEEN_WITHIN_IN_PIXELS, (named - middle) / within))
        middle = middle + numpy.linalg.lstsq(numpy.vstack((seen, kept)), wanted, rcond=None)[0]

    return float(middle[0]), float(middle[1])


def _away_from(point: Point, size: tuple[int, int]) -> numpy.ndarray:
    rows, columns = numpy.ogrid[:size[0], :size[1]]

    return numpy.hypot(columns + 0.5 - point[0], rows + 0.5 - point[1])
