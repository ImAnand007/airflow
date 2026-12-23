from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

import numpy

from .pile import gaps, has_room, heights, lands_at, with_shape, without_full_rows
from .schema import Shape, turned

# How much a full row, a gap, each row of height and each step between two columns count for a pile that stays low,
# level and with no gaps.
ROW_GONE, GAP, HEIGHT, STEP = 0.76, 0.36, 0.51, 0.18
Falling = tuple[Shape, int, int]     # what comes down, the column of its left side and the row of its top


@dataclass(frozen=True, eq=False)
class Fit:
    column: int                      # of its left side
    turns: int                       # quarter turns to the right
    shape: Shape                     # as it lands
    row: int                         # where its top comes to
    rows_gone: int
    gaps_made: int                   # under it, which it leaves with something over them
    after: numpy.ndarray             # the pile once it landed and the full rows went

    @cached_property
    def evenness(self) -> float:
        """How good the pile is after it: low, level, with few gaps."""
        tall = heights(self.after)
        steps = sum(abs(one - other) for one, other in zip(tall, tall[1:], strict=False))

        return ROW_GONE * self.rows_gone - GAP * gaps(self.after) - HEIGHT * sum(tall) - STEP * steps


def fits(pile: numpy.ndarray, shape: Shape, column: int, row: int) -> list[Fit]:
    """Every place where a thing can be let go, the one that leaves the best pile first.

    Args:
        pile: Which cells are taken.
        shape: The thing as it is drawn now.
        column: Where its left side is.
        row: The row its top will be at when it is moved: what stands higher is in its way.
    """
    before, found, seen = gaps(pile), [], set()
    for turns in range(4):
        looks = turned(shape, turns)
        if looks in seen:
            continue
        seen.add(looks)
        for place in _within_reach(pile, looks, min(column, pile.shape[1] - len(looks[0])), row):
            lands = lands_at(pile, looks, place, row)
            grown = with_shape(pile, looks, place, lands)
            after, gone = without_full_rows(grown)
            found.append(Fit(place, turns, looks, lands, gone, gaps(grown) - before, after))

    return sorted(found, key=lambda fit: fit.evenness, reverse=True)


def fits_of_two(pile: numpy.ndarray, first: Falling, second: Falling | None, most: int) -> list[tuple[Fit, Fit | None]]:
    """The places of a thing, each with the best one of the thing after it when that is known, the best two first."""
    alone = fits(pile, *first)[:most]
    if second is None:
        return [(fit, None) for fit in alone]

    pairs = [(fit, best) for fit in alone if (best := next(iter(fits(fit.after, *second)), None)) is not None]

    return sorted(pairs, key=lambda pair: ROW_GONE * pair[0].rows_gone + pair[1].evenness, reverse=True)


def _within_reach(pile: numpy.ndarray, shape: Shape, column: int, row: int) -> Sequence[int]:
    """The columns it can be brought to at a row, with nothing in between."""
    if not has_room(pile, shape, column, row):
        return ()

    left = right = column
    while has_room(pile, shape, left - 1, row):
        left -= 1
    while has_room(pile, shape, right + 1, row):
        right += 1

    return range(left, right + 1)
