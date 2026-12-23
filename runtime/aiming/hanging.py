from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from math import dist

import numpy

from ..steering.schema import Look
from .discs import Disc, apart_in_radii, color_at, discs_in
from .limits import (LEAST_DISCS, LEAST_SHARE_OF_A_LINE, LEAST_WALL_LEVELS, RADII_OF_THINGS_IN_PIXELS,
                     TOUCHES_WITHIN_IN_RADII)

CLEAR_OF_THE_MIDDLE_IN_RADII = 2.5   # what is nearer to where it is let go is a part of that
NEARLY_THE_CLEAREST = 0.98
MOST_AROUND_AN_OUTLINE = 1.25        # of its size: two that touch lie that far apart, for each of them
MOST_COMPARED = 5
SMALLEST_SHARE, LARGEST_SHARE = 0.75, 1.5     # of the size of what is held, which may be half hidden
ROWS_OF_A_WALL_IN_RADII = 13.0
MOST_COMES_DOWN_IN_RADII = 3.0       # what they hang from, between two looks
LEAST_OF_THE_OUTLINE = 0.7           # of the usual one of them: less is a figure behind them
LEAST_OF_THE_COLOR = 0.55
REACHES_THE_TOP_IN_RADII = 1.8       # from the line above them to the middle of one that hangs from it
FOLLOWING_WITHIN_IN_RADII = 6.0      # of what is held, for what comes next
FOLLOWING_FROM_IN_RADII = 1.8


@dataclass(frozen=True)
class Field:
    """What hangs in the way of something round that is let go: the round things, and the lines around them if any."""

    loaded: Disc
    discs: tuple[Disc, ...]
    left: float | None
    right: float | None
    top: float | None = None         # the line they hang from
    following: Disc | None = None    # what is held after this one
    loose: tuple[Disc, ...] = ()     # what hangs from nothing: on its way, falling, or a part of a message

    def is_same(self, other: Field) -> bool:
        """Whether the same things hang at the same places, with the same color held."""
        places, before = ({(round(disc.middle[0] / disc.radius), round(disc.middle[1] / disc.radius)) for disc in field.discs}
                          for field in (self, other))

        return len(self.discs) == len(other.discs) and len(places ^ before) <= 2 and self.loaded.is_like(other.loaded)


@dataclass(frozen=True)
class Known:
    """What does not change from one look to the next: how large the things are, and about where they hang from."""

    radius: float                    # the size at which their outlines are clearest
    outer: float                     # and half of how far apart two lie that touch
    top: float | None = None


def known_in(look: Look, middle: Disc) -> Known | None:
    """How large the round things ahead of a middle are: the size at which their outlines are clearest, and how close they lie."""
    sizes = [size for size in RADII_OF_THINGS_IN_PIXELS if SMALLEST_SHARE <= size / middle.radius <= LARGEST_SHARE]
    clear = {size: _clearness(_ahead(look, middle, size)) for size in sizes}
    most = max(clear.values(), default=0.0)
    fitting = [size for size, merit in clear.items() if merit >= NEARLY_THE_CLEAREST * most]
    if not most:
        return None

    radius = sum(fitting) / len(fitting)
    found = _clear_ones(_ahead(look, middle, radius))
    nearest = sorted(min(dist(disc.middle, other.middle) for other in found if other is not disc) for disc in found if len(found) > 1)
    apart = nearest[len(nearest) // 2] / 2 if nearest else 0.0

    return Known(radius, apart if radius <= apart <= MOST_AROUND_AN_OUTLINE * radius else max(fitting))


def field_in(look: Look, middle: Disc, known: Known, least: int = LEAST_DISCS) -> Field | None:
    """What hangs ahead of a middle that lets something round go; None when fewer such things than these are seen.

    What is as large but pale, or has a faint outline, is a figure behind them. Nothing hangs above the line they hang
    from, and what touches nothing that reaches it does not hang: it is on its way, or is no such thing.
    """
    radius = known.radius
    color, found = color_at(look, middle.middle, radius), _clear_ones(_ahead(look, middle, radius))
    if color is None or not found:
        return None

    found = [replace(disc, radius=known.outer) for disc in found]
    left, right = _walls(look, middle, radius)
    tops = _lines_above(look, (left, right), _lowest(middle, radius)) if left is not None and right is not None else []
    if known.top is not None:
        tops = [top for top in tops if abs(top - known.top) <= MOST_COMES_DOWN_IN_RADII * radius]
    hanging = [(held_up(found, [number for number, disc in enumerate(found) if disc.middle[1] > top], top), top) for top in tops]
    numbers, top = max(hanging, key=lambda each: (len(each[0]), each[1]), default=(range(len(found)), None))
    held = Disc(middle.middle, known.outer, color)
    inside = tuple(found[number] for number in sorted(numbers))
    loose = tuple(disc for number, disc in enumerate(found) if number not in numbers and (top is None or disc.middle[1] > top))

    return Field(held, inside, left, right, top, _following(look, replace(held, radius=radius)), loose) if len(inside) >= least else None


def held_up(discs: Sequence[Disc], numbers: Collection[int], top: float | None) -> set[int]:
    """The ones, by their number, that touch the top or others that do."""
    if not numbers:
        return set()

    highest = min(discs[number].middle[1] for number in numbers)
    limit = top + REACHES_THE_TOP_IN_RADII * discs[0].radius if top is not None else highest + discs[0].radius
    left = set(numbers)
    waiting, held = [number for number in left if discs[number].middle[1] <= limit], set()
    while waiting:
        number = waiting.pop()
        if number in held:
            continue
        held.add(number)
        waiting += [other for other in left - held if touch(discs[number], discs[other])]

    return held


def touch(one: Disc, other: Disc) -> bool:
    """Whether two of them lie next to each other."""
    return apart_in_radii(one, other) <= TOUCHES_WITHIN_IN_RADII


def _lowest(middle: Disc, radius: float) -> float:
    return middle.middle[1] - CLEAR_OF_THE_MIDDLE_IN_RADII * radius


def _ahead(look: Look, middle: Disc, radius: float) -> list[Disc]:
    """The round things between the walls and above what is held."""
    left, right = _walls(look, middle, radius)
    first, last = int(left or 0.0), int(right or look.colors.shape[1])
    part = Look(look.at, look.colors[:int(_lowest(middle, radius) + radius), first:last])

    return [replace(disc, middle=(disc.middle[0] + first, disc.middle[1])) for disc in discs_in(part, radius)]


def _clearness(discs: Sequence[Disc]) -> float:
    """How strong the outline of the clearest ones is, for a size that does not fit gives more of them and not better ones."""
    best = sorted((disc.outline for disc in discs), reverse=True)[:MOST_COMPARED]

    return sum(best) / len(best) if best else 0.0


def _clear_ones(discs: Sequence[Disc]) -> list[Disc]:
    if not discs:
        return []

    outline = sorted(disc.outline for disc in discs)[-(len(discs) + 3) // 4]            # as the clearest ones have it
    vividness = sorted(disc.vividness for disc in discs)[-(len(discs) + 3) // 4]

    return [disc for disc in discs if disc.outline >= LEAST_OF_THE_OUTLINE * outline
            and disc.vividness >= LEAST_OF_THE_COLOR * vividness]


def _following(look: Look, held: Disc) -> Disc | None:
    """What is drawn near what is held as one more of them: the nearest one, which does not hang."""
    near = [disc for disc in discs_in(look, held.radius)
            if FOLLOWING_FROM_IN_RADII * held.radius < dist(disc.middle, held.middle) <= FOLLOWING_WITHIN_IN_RADII * held.radius
            and disc.middle[1] > held.middle[1] - CLEAR_OF_THE_MIDDLE_IN_RADII * held.radius]
    usual = max((disc.vividness for disc in near), default=0.0)
    clear = [disc for disc in near if disc.vividness >= LEAST_OF_THE_COLOR * usual and disc.outline >= LEAST_OF_THE_OUTLINE * 100]

    return min(clear, key=lambda disc: dist(disc.middle, held.middle), default=None)


def _walls(look: Look, middle: Disc, radius: float) -> tuple[float | None, float | None]:
    """The upright lines nearest to a middle at each side, along a good part of the way ahead; None where there is none."""
    x, lowest = middle.middle[0], int(_lowest(middle, radius))
    part = look.colors[max(0, lowest - int(ROWS_OF_A_WALL_IN_RADII * radius)):max(1, lowest)]
    lines = _lines(part[:, 2:] - part[:, :-2], 0) + 1
    before, after = lines[lines < x - 2 * radius], lines[lines > x + 2 * radius]

    return (float(before[-1]) if len(before) else None), (float(after[0]) if len(after) else None)


def _lines_above(look: Look, sides: tuple[float, float], lowest: float) -> list[float]:
    """The lines that go from one wall to the other above a place, the lower edge of each."""
    part = look.colors[:int(lowest), int(sides[0]) + 2:int(sides[1]) - 1]
    lines = _lines(part[2:] - part[:-2], 1) + 1

    return [float(line) for line, following in zip(lines, [*lines[1:], numpy.inf], strict=True) if following - line > 1]


def _lines(steps: numpy.ndarray, axis: int) -> numpy.ndarray:
    """Where the drawing has an edge nearly all along an axis."""
    if not steps.size:
        return numpy.zeros(0, dtype=int)

    return numpy.nonzero((numpy.abs(steps).max(axis=2) >= LEAST_WALL_LEVELS).mean(axis=axis) >= LEAST_SHARE_OF_A_LINE)[0]
