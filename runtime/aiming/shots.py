from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import cos, dist, radians, sin

import numpy

from ..steering.schema import Look, Point
from .discs import Disc, apart_in_radii, color_at, discs_in
from .limits import (FURTHEST_WAY_IN_DEGREES, HITS_WITHIN_IN_RADII, LEAST_DISCS, LEAST_SHARE_OF_A_WALL, LEAST_WALL_LEVELS,
                     MOST_SHOTS_TOLD, NARROWEST_WAY_IN_DEGREES, TOUCHES_WITHIN_IN_RADII, WAY_STEP_IN_DEGREES)

CLEAR_OF_THE_MIDDLE_IN_RADII = 2.5   # what is nearer to where it is let go is a part of that
NEARLY_ALL = 0.9
RADII_TRIED = (-1.0, 0.0, 1.0, 2.0)  # what is loaded may be half hidden, and look smaller than the others


@dataclass(frozen=True)
class Field:
    """What hangs in the way of something round that is let go: the round things, and the side walls when there are any."""

    loaded: Disc
    discs: tuple[Disc, ...]
    left: float | None
    right: float | None

    def is_same(self, other: Field) -> bool:
        """Whether the same things hang at the same places, with the same color held."""
        places, before = ({(round(disc.middle[0] / disc.radius), round(disc.middle[1] / disc.radius)) for disc in field.discs}
                          for field in (self, other))

        return len(self.discs) == len(other.discs) and len(places ^ before) <= 2 and self.loaded.is_like(other.loaded)


@dataclass(frozen=True)
class Shot:
    aim: Point                       # where to point: where it comes to lie, or where it meets the wall first
    lands: Point
    alike: int                       # of its color that touch it there, with those that touch them
    hanging: int                     # others that touch the rest only through those
    has_bounce: bool
    width: float                     # how much the heading may be off, in degrees


def field_in(look: Look, middle: Disc, least: int = LEAST_DISCS) -> Field | None:
    """What hangs ahead of a middle that lets something round go; None when fewer such things than these are seen."""
    tried = [_hanging_in(look, middle, middle.radius + more) for more in RADII_TRIED]
    most = max(map(len, tried))
    if most < least:
        return None

    found = next(discs for discs in reversed(tried) if len(discs) >= NEARLY_ALL * most)      # to their outer edge

    radius = found[0].radius
    color = color_at(look, middle.middle, radius)
    if color is None:
        return None

    left, right = _walls(look, found, middle.middle[1] - CLEAR_OF_THE_MIDDLE_IN_RADII * radius)
    inside = tuple(disc for disc in found if (left is None or disc.middle[0] > left) and (right is None or disc.middle[0] < right))

    return Field(Disc(middle.middle, radius, color), inside, left, right) if len(inside) >= least else None


def shots_in(field: Field) -> list[Shot]:
    """Where what is loaded can come to lie next to its own color, the most of them first, one way to each place."""
    ways = [(heading, _way(field, heading)) for heading in
            numpy.arange(-FURTHEST_WAY_IN_DEGREES, FURTHEST_WAY_IN_DEGREES + 0.1, WAY_STEP_IN_DEGREES)]
    shots: list[Shot] = []
    run: list[tuple[Point, Point, frozenset[int]]] = []
    for _, way in [*ways, (0.0, None)]:
        group = _group_at(field, way[1]) if way is not None else frozenset()
        bounces = way is not None and way[0] != way[1]
        if run and (group != run[-1][2] or bounces != (run[-1][0] != run[-1][1])):
            shots += _shot(field, run)
            run = []
        if group:
            run.append((*way, group))

    best = sorted(shots, key=lambda shot: (shot.alike >= 2, shot.alike + shot.hanging, not shot.has_bounce, shot.width), reverse=True)
    chosen: list[Shot] = []
    for shot in best:
        if all(dist(shot.lands, other.lands) > field.loaded.radius * 2 for other in chosen):
            chosen.append(shot)

    return chosen[:MOST_SHOTS_TOLD] or _furthest_up(ways)


def _furthest_up(ways: Sequence[tuple[float, tuple[Point, Point] | None]]) -> list[Shot]:
    """The straight way that ends highest at each side of the middle, for what finds none of its color."""
    straight = [(heading, way[1]) for heading, way in ways if way is not None and way[0] == way[1]]
    sides = [[each for each in straight if each[0] < 0], [each for each in straight if each[0] > 0]]
    best = [min(side, key=lambda each: each[1][1])[1] for side in sides if side]

    return [Shot(place, place, 0, 0, False, WAY_STEP_IN_DEGREES) for place in sorted(best, key=lambda place: place[1])]


def _hanging_in(look: Look, middle: Disc, radius: float) -> list[Disc]:
    lowest = middle.middle[1] - CLEAR_OF_THE_MIDDLE_IN_RADII * radius

    return [disc for disc in discs_in(look, radius) if disc.middle[1] < lowest]


def _walls(look: Look, discs: Sequence[Disc], lowest: float) -> tuple[float | None, float | None]:
    """The upright lines nearest to the round things at each side of them, None where there is none."""
    levels = look.colors.astype(numpy.float32)
    top = int(min(disc.middle[1] for disc in discs))
    rows = levels[top:max(top + 1, int(lowest))]
    shares = numpy.zeros(levels.shape[1])
    shares[1:-1] = (numpy.abs(rows[:, 2:] - rows[:, :-2]).max(axis=2) >= LEAST_WALL_LEVELS).mean(axis=0)
    lines = numpy.nonzero(shares >= LEAST_SHARE_OF_A_WALL)[0]
    middle = float(numpy.median([disc.middle[0] for disc in discs]))
    before, after = lines[lines < middle], lines[lines > middle]

    return (float(before[-1]) if len(before) else None), (float(after[0]) if len(after) else None)


def _way(field: Field, heading: float) -> tuple[Point, Point] | None:
    """Where to point for a heading, and where it comes to lie; None when it leaves, or meets a wall a second time."""
    (x, y), radius = field.loaded.middle, field.loaded.radius
    right, down = sin(radians(heading)), -cos(radians(heading))
    top = min(disc.middle[1] for disc in field.discs)
    middles = numpy.array([disc.middle for disc in field.discs])
    wall: Point | None = None
    while y > top:
        x, y = x + right, y + down
        if (numpy.hypot(middles[:, 0] - x, middles[:, 1] - y) <= HITS_WITHIN_IN_RADII * radius).any():
            break
        is_at_a_wall = (right < 0 and field.left is not None and x - radius <= field.left
                        or right > 0 and field.right is not None and x + radius >= field.right)
        if is_at_a_wall and wall is not None:
            return None
        if is_at_a_wall:
            wall, right = (x, y), -right
        if (field.left is None and x < 0) or (field.right is None and x > middles[:, 0].max() + 20 * radius):
            return None

    return wall or (x, y), (x, y)


def _group_at(field: Field, place: Point) -> frozenset[int]:
    """The ones of the color that is loaded that touch a place, and those that touch them."""
    alike = {number for number, disc in enumerate(field.discs) if disc.is_like(field.loaded)}
    landed = Disc(place, field.loaded.radius, field.loaded.color)
    waiting = [number for number in alike if apart_in_radii(field.discs[number], landed) <= TOUCHES_WITHIN_IN_RADII]
    group: set[int] = set()
    while waiting:
        number = waiting.pop()
        if number in group:
            continue
        group.add(number)
        waiting += [other for other in alike - group if _touch(field.discs[number], field.discs[other])]

    return frozenset(group)


def _shot(field: Field, run: Sequence[tuple[Point, Point, frozenset[int]]]) -> list[Shot]:
    width = len(run) * WAY_STEP_IN_DEGREES
    if width < NARROWEST_WAY_IN_DEGREES:
        return []

    aim, lands, group = run[len(run) // 2]

    return [Shot(aim, lands, len(group), _hanging_from(field, group), aim != lands, width)]


def _hanging_from(field: Field, group: frozenset[int]) -> int:
    """How many others would touch nothing that reaches the top without a group."""
    top = min(disc.middle[1] for disc in field.discs) + field.loaded.radius
    left = set(range(len(field.discs))) - group
    waiting, held = [number for number in left if field.discs[number].middle[1] <= top], set()
    while waiting:
        number = waiting.pop()
        if number in held:
            continue
        held.add(number)
        waiting += [other for other in left - held if _touch(field.discs[number], field.discs[other])]

    return len(left - held)


def _touch(one: Disc, other: Disc) -> bool:
    return apart_in_radii(one, other) <= TOUCHES_WITHIN_IN_RADII
