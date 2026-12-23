from __future__ import annotations

import numpy

from .schema import Shape


def has_room(pile: numpy.ndarray, shape: Shape, column: int, row: int) -> bool:
    """Whether a shape fits with its top-left cell there; over the top there is always room."""
    rows, columns = pile.shape
    if column < 0 or column + len(shape[0]) > columns or row + len(shape) > rows:
        return False

    hidden = max(0, -row)
    under = pile[row + hidden:row + len(shape), column:column + len(shape[0])]

    return not (under & numpy.array(shape[hidden:], dtype=bool).reshape(under.shape)).any()


def lands_at(pile: numpy.ndarray, shape: Shape, column: int, row: int) -> int | None:
    """The row its top comes to when it is let go from a row; None when it does not fit there."""
    if not has_room(pile, shape, column, row):
        return None
    while has_room(pile, shape, column, row + 1):
        row += 1

    return row


def with_shape(pile: numpy.ndarray, shape: Shape, column: int, row: int) -> numpy.ndarray:
    """The pile with a shape on it."""
    grown = pile.copy()
    for down, cells in enumerate(shape):
        for across, is_taken in enumerate(cells):
            if is_taken and row + down >= 0:
                grown[row + down, column + across] = True

    return grown


def without_full_rows(pile: numpy.ndarray) -> tuple[numpy.ndarray, int]:
    """The pile after its full rows went, and how many they were."""
    left = pile[~pile.all(axis=1)]
    gone = len(pile) - len(left)

    return numpy.vstack((numpy.zeros((gone, pile.shape[1]), dtype=bool), left)), gone


def heights(pile: numpy.ndarray) -> list[int]:
    """How many rows up each column is taken, from left to right."""
    return [int(len(pile) - column.argmax()) if column.any() else 0 for column in pile.T]


def gaps(pile: numpy.ndarray) -> int:
    """How many empty cells have something over them."""
    return int((numpy.logical_or.accumulate(pile, axis=0) & ~pile).sum())
