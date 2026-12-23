from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import numpy

from .fits import Fit, fits_of_two
from .limits import MOST_PLACES_TOLD, MOST_PLACES_TRIED, SPARE_ROWS
from .pile import lands_at
from .schema import Piece, Scene, Shape


@dataclass(frozen=True, eq=False)
class Plan:
    """What the lines of a reply are planned on: the pile, what they place, in its order, and where it fits."""

    pile: numpy.ndarray
    shapes: tuple[Shape, ...]
    places: tuple[tuple[Fit, Fit | None], ...]


def plan_for(scene: Scene, following: Shape | None, rows_until_it_runs: float) -> Plan | None:
    """What the first line of a reply can place, and where it fits.

    Args:
        scene: The window as it is now, with something coming down.
        following: What comes after it, when it is known.
        rows_until_it_runs: How many rows things come down by themselves until that line runs.
    """
    piece, columns = scene.piece, scene.pile.shape[1]
    row = int(piece.row)
    lands = lands_at(scene.pile, piece.shape, piece.column, row)
    if lands is None:
        return None

    lower = max(row, min(row + ceil(rows_until_it_runs) + SPARE_ROWS, lands - 1))
    after = (following, (columns - len(following[0])) // 2, 0) if following else None       # it comes in at the middle
    places = fits_of_two(scene.pile, (piece.shape, piece.column, lower), after, MOST_PLACES_TRIED)

    return Plan(scene.pile, (piece.shape, following) if following else (piece.shape,), tuple(places[:MOST_PLACES_TOLD]))


def rows_left(pile: numpy.ndarray, piece: Piece) -> int:
    """How many rows it can still come down before the pile limits where it can go: until it is level with its top."""
    taken = numpy.nonzero(pile.any(axis=1))[0]
    top = int(taken[0]) if len(taken) else len(pile)

    return top - piece.height - ceil(piece.row)
