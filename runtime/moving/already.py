from __future__ import annotations

from dataclasses import dataclass, replace
from math import ceil, floor, hypot
from typing import TYPE_CHECKING

import numpy

from ..perception.schema import Region
from .enums import Ending
from .limits import LEAST_LEVELS_APART, LEAST_SHOTS
from .reel import Shot
from .schema import Mover, Point

if TYPE_CHECKING:
    from numpy import ndarray

LEAST_PIXELS_APART = 2               # of a small view
LATE_IN_SECONDS = 0.1                # what went by this long ago is still there for whoever waits for it


@dataclass(frozen=True)
class Before:
    ending: Ending | None = None     # how the wait ends with no look at all, when what went before already says it
    is_visited: bool = False         # something that moves is at the place, and was there in the picture too


def since_the_picture(shots: list[Shot], pictured_at: float, part: Region, *, is_moving: bool) -> Before:
    """What happened at a place between the picture a wait was planned on and the moment it begins.

    Args:
        shots: The last views of the window, oldest first.
        pictured_at: When the picture was taken.
        part: The place, on the screen.
        is_moving: Whether the window moves by itself, so that what is seen there may go by and leave.
    """
    pictured = [shot for shot in shots if shot.at <= pictured_at]
    later = [shot for shot in shots if shot.at > pictured_at]
    if not pictured or not later:
        return Before()

    in_picture, now = _cut(pictured[-1], part), _cut(later[-1], part)
    if not is_moving:
        return Before(Ending.CAME if _differ(in_picture, now) else None)
    if len(shots) < LEAST_SHOTS:
        return Before()

    behind = numpy.median(numpy.stack([_cut(shot, part) for shot in shots]), axis=0)
    was_there, is_there = _differ(in_picture, behind), _differ(now, behind)
    if was_there:
        return Before(is_visited=is_there)
    if is_there:
        return Before(Ending.CAME)
    has_gone_by = any(_differ(_cut(shot, part), behind) for shot in later)

    return Before(Ending.PASSED if has_gone_by else None)


def has_passed(movers: tuple[Mover, ...], point: Point, reach: float, now: float) -> bool:
    """Whether the only thing that goes along a line through a point is past it and goes away from it.

    Args:
        movers: What moves in the window, as it did in the picture.
        point: The place of a wait, on the screen.
        reach: How far from the point it is looked at.
        now: The moment the wait begins.
    """
    on_its_line = [mover for mover in movers if _aside(mover, point) <= reach]
    if not on_its_line:
        return False

    return all(_ahead(mover, point, now - LATE_IN_SECONDS) < -reach for mover in on_its_line)


def heading_to(movers: tuple[Mover, ...], point: Point, reach: float, now: float) -> Mover | None:
    """What goes to a point in a straight line, the most certain first; None when nothing does."""
    return next((mover for mover in movers
                 if _aside(mover, point) <= reach and _ahead(mover, point, now) > 0), None)


def turned_to(comer: Mover | None, point: Point) -> Mover | None:
    """What got to the last place of a reply, on its way from there to the next one; None when nothing is known to."""
    if comer is None:
        return None

    across, down = point[0] - comer.front[0], point[1] - comer.front[1]
    distance = hypot(across, down)
    if distance == 0:
        return None

    return replace(comer, velocity=(across / distance * comer.speed, down / distance * comer.speed))


def _ahead(mover: Mover, point: Point, moment: float) -> float:
    """How far its front has to go to the point; less than zero once it is past it."""
    (x, y), (across, down) = mover.front_at(moment), mover.way

    return (point[0] - x) * across + (point[1] - y) * down


def _aside(mover: Mover, point: Point) -> float:
    """How far from its body its line leaves the point."""
    (x, y), (across, down), (width, height) = mover.front, mover.way, mover.size
    half_width = (abs(down) * width + abs(across) * height) / 2

    return max(0.0, abs((point[0] - x) * down - (point[1] - y) * across) - half_width)


def _cut(shot: Shot, part: Region) -> ndarray:
    left, top, width, height = shot.frame
    rows, columns = shot.levels.shape
    across, down = columns / width, rows / height
    first_column, first_row = floor((part[0] - left) * across), floor((part[1] - top) * down)
    last_column, last_row = ceil((part[0] + part[2] - left) * across), ceil((part[1] + part[3] - top) * down)

    return shot.levels[max(0, first_row):max(1, last_row), max(0, first_column):max(1, last_column)].astype(numpy.int16)


def _differ(one: ndarray, other: ndarray) -> bool:
    return int((numpy.abs(one - other) >= LEAST_LEVELS_APART).sum()) >= LEAST_PIXELS_APART
