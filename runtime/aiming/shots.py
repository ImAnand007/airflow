from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import dist

import numpy

from ..steering.schema import Point
from .discs import Disc, apart_in_radii
from .hanging import Field, held_up, touch
from .limits import (FURTHEST_WAY_IN_DEGREES, HITS_WITHIN_IN_RADII, MOST_SHOTS_TRIED, NARROWEST_WAY_IN_DEGREES,
                     TOUCHES_WITHIN_IN_RADII, WAY_STEP_IN_DEGREES)

HEADINGS = numpy.arange(-FURTHEST_WAY_IN_DEGREES, FURTHEST_WAY_IN_DEGREES + 0.1, WAY_STEP_IN_DEGREES)
MOST_STEPS = 1200
ENOUGH_ROOM_IN_RADII, COST_OF_A_RADIUS = 10.0, 0.5
ENOUGH_ALIKE = 2                     # of its color that it touches, for all of them to go in most surfaces of this kind


@dataclass(frozen=True)
class Shot:
    aim: Point                       # where to point: where it comes to lie, or where it meets the wall first
    lands: Point
    alike: int                       # of its color that touch it there, with those that touch them
    hanging: int                     # others that touch the rest only through those
    has_bounce: bool
    width: float                     # how much the heading may be off, in degrees
    room: float                      # from where it is let go to where it lies, in radii

    @property
    def worth(self) -> float:
        """How good it is: the more go with it the better, and one that waits for another of its color is next best.

        One that stays near to where it is let go is in the way of all that follow, and may end it.
        """
        if self.alike >= ENOUGH_ALIKE:
            return 3 + self.alike + self.hanging

        return 1.5 * self.alike - COST_OF_A_RADIUS * max(0.0, ENOUGH_ROOM_IN_RADII - self.room)


def shots_in(field: Field) -> list[Shot]:
    """Where what is loaded can come to lie, the best first: next to its own color, or else furthest up."""
    ways, shots = _ways(field), []
    run: list[tuple[Point, Point, frozenset[int]]] = []
    for way in [*ways, None]:
        group = group_at(field, way[1]) if way is not None else frozenset()
        bounces = way is not None and way[0] != way[1]
        if run and (group != run[-1][2] or bounces != (run[-1][0] != run[-1][1])):
            width = len(run) * WAY_STEP_IN_DEGREES
            shots += [_shot(field, run[len(run) // 2], width)] if width >= NARROWEST_WAY_IN_DEGREES else []
            run = []
        if group:
            run.append((*way, group))

    chosen: list[Shot] = []
    for shot in sorted([*shots, *_furthest_up(field, ways), *_under_others(field, ways)], key=lambda shot: (shot.worth, not shot.has_bounce, shot.width), reverse=True):
        if all(dist(shot.lands, other.lands) > field.loaded.radius * 2 for other in chosen):
            chosen.append(shot)

    return chosen[:MOST_SHOTS_TRIED]


def shot_at(field: Field, point: Point) -> Shot | None:
    """What a way to a point comes to now; None when it does not come to lie anywhere."""
    way = (point[0] - field.loaded.middle[0], field.loaded.middle[1] - point[1])
    number = int(numpy.abs(HEADINGS - numpy.degrees(numpy.arctan2(*way))).argmin())
    found = _ways(field)[number]
    if found is None:
        return None

    return _shot(field, (*found, group_at(field, found[1])), WAY_STEP_IN_DEGREES)


def _furthest_up(field: Field, ways: Sequence[tuple[Point, Point] | None]) -> list[Shot]:
    """The straight way that ends highest at each side of the middle, for what finds none of its color."""
    straight = [(heading, way[1]) for heading, way in zip(HEADINGS, ways, strict=True) if way is not None and way[0] == way[1]]
    sides = [[each for each in straight if each[0] < 0], [each for each in straight if each[0] > 0]]
    best = [min(side, key=lambda each: each[1][1])[1] for side in sides if side]

    return [_shot(field, (place, place, frozenset()), WAY_STEP_IN_DEGREES) for place in sorted(best, key=lambda place: place[1])]


def _under_others(field: Field, ways: Sequence[tuple[Point, Point] | None]) -> list[Shot]:
    """The straight way to below each one of another color, touching nothing else: it goes with that one later."""
    radius, lowest = field.loaded.radius, {}
    clear_of_the_top = field.top + 2 * radius if field.top is not None else 0.0
    for place in [way[1] for way in ways if way is not None and way[0] == way[1] and way[1][1] > clear_of_the_top]:
        landed = Disc(place, radius, field.loaded.color)
        touched = [number for number, disc in enumerate(field.discs) if apart_in_radii(disc, landed) <= TOUCHES_WITHIN_IN_RADII]
        if len(touched) == 1 and not field.discs[touched[0]].is_like(field.loaded):
            lowest[touched[0]] = max(lowest.get(touched[0], place), place, key=lambda each: each[1])

    return [_shot(field, (place, place, frozenset()), WAY_STEP_IN_DEGREES) for place in lowest.values()]


def _ways(field: Field) -> list[tuple[Point, Point] | None]:
    """For each heading, where to point and where it comes to lie; None when it leaves, or meets a wall a second time."""
    radius, count = field.loaded.radius, len(HEADINGS)
    top = field.top + radius if field.top is not None else min((disc.middle[1] for disc in field.discs), default=radius)
    middles = numpy.array([disc.middle for disc in field.discs]).reshape(-1, 2)
    x, y = (numpy.full(count, each, dtype=float) for each in field.loaded.middle)
    right, down = numpy.sin(numpy.radians(HEADINGS)), -numpy.cos(numpy.radians(HEADINGS))
    lowest, highest = (-numpy.inf if field.left is None else field.left + radius,
                       numpy.inf if field.right is None else field.right - radius)
    walls: list[Point | None] = [None] * count
    goes, is_out = numpy.ones(count, dtype=bool), numpy.zeros(count, dtype=bool)
    for _ in range(MOST_STEPS):
        x, y = x + right * goes, y + down * goes
        hits = numpy.hypot(middles[:, 0, None] - x, middles[:, 1, None] - y) <= HITS_WITHIN_IN_RADII * radius
        goes &= ~hits.any(axis=0) & (y > top)
        for number in numpy.nonzero(goes & ((x <= lowest) & (right < 0) | (x >= highest) & (right > 0)))[0]:
            is_out[number] |= walls[number] is not None
            walls[number], right[number] = (float(x[number]), float(y[number])), -right[number]
        goes &= ~is_out
        if not goes.any():
            break

    return [None if out else (wall or (float(at_x), float(at_y)), (float(at_x), float(at_y)))
            for out, wall, at_x, at_y in zip(is_out | goes, walls, x, y, strict=True)]


def group_at(field: Field, place: Point) -> frozenset[int]:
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
        waiting += [other for other in alike - group if touch(field.discs[number], field.discs[other])]

    return frozenset(group)


def _shot(field: Field, way: tuple[Point, Point, frozenset[int]], width: float) -> Shot:
    aim, lands, group = way
    room = dist(lands, field.loaded.middle) / field.loaded.radius

    return Shot(aim, lands, len(group), _only_through(field, group), aim != lands, width, room)


def _only_through(field: Field, group: frozenset[int]) -> int:
    """How many others touch the top only through a group."""
    others = set(range(len(field.discs))) - group

    return len(others - held_up(field.discs, others, field.top))
