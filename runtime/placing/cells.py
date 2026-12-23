from __future__ import annotations

from collections.abc import Collection

import numpy

from .schema import Piece, Shape

Cells = frozenset[tuple[int, int]]   # each its column and its row


def middles(number: int, size: float, length: int) -> tuple[numpy.ndarray, numpy.ndarray]:
    """Where the middle half of each cell begins and ends."""
    first = numpy.arange(number) * size

    return (numpy.clip(numpy.round(first + size / 4), 0, length).astype(int),
            numpy.clip(numpy.round(first + size * 3 / 4), 0, length).astype(int))


def is_thick(covered: numpy.ndarray) -> numpy.ndarray:
    """Which pixels are part of something that is more than a line."""
    core = covered[1:-1, 1:-1] & covered[:-2, 1:-1] & covered[2:, 1:-1] & covered[1:-1, :-2] & covered[1:-1, 2:]
    grown = numpy.zeros_like(covered)
    for down in (0, 1, 2):
        for across in (0, 1, 2):
            grown[down:down + core.shape[0], across:across + core.shape[1]] |= core

    return grown


def highest(loose: numpy.ndarray) -> Cells:
    """The highest group of cells that touch each other at a side."""
    left = {(int(column), int(row)) for row, column in zip(*numpy.nonzero(loose), strict=True)}
    if not left:
        return frozenset()

    waiting, group = [min(left, key=lambda cell: (cell[1], cell[0]))], set()
    while waiting:
        column, row = cell = waiting.pop()
        if cell not in left:
            continue
        left.discard(cell)
        group.add(cell)
        waiting += [(column + 1, row), (column - 1, row), (column, row + 1), (column, row - 1)]

    return frozenset(group)


def piece_of(cells: Cells) -> Piece:
    """The thing that takes these cells."""
    first, top = min(column for column, _ in cells), min(row for _, row in cells)
    width, height = max(column for column, _ in cells) - first + 1, max(row for _, row in cells) - top + 1
    shape = tuple(tuple((first + across, top + down) in cells for across in range(width)) for down in range(height))

    return Piece(shape, first, float(top))


def cells_at(piece: Piece, top: float) -> frozenset[tuple[int, float]]:
    """The cells it takes with its top at a row."""
    return frozenset((piece.column + across, top + down) for down, cells in enumerate(piece.shape)
                     for across, is_taken in enumerate(cells) if is_taken)


def comes_down(before: Piece, now: Piece) -> bool:
    """Whether it is the same thing, lower."""
    return (before.shape, before.column) == (now.shape, now.column) and now.row > before.row


def count(shape: Shape) -> int:
    """How many cells it takes."""
    return sum(map(sum, shape))


def rows_of(cells: Collection[tuple[int, int]]) -> list[int]:
    """The row of each cell, to take them out of a pile."""
    return [row for _, row in cells]


def columns_of(cells: Collection[tuple[int, int]]) -> list[int]:
    """The column of each cell."""
    return [column for column, _ in cells]
