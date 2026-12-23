from __future__ import annotations

import numpy

from ..steering.schema import Point


def boxes_of(mask: numpy.ndarray, least: Point, most: Point) -> list[tuple[int, int, int, int]]:
    """Where the separate pieces of a mask are that have about a size, however many others there are.

    Args:
        mask: What is of a piece.
        least: The least width and height of a box.
        most: The most width and height of a box.

    Returns:
        (left, top, right, bottom) of each piece, whose pixels touch by a side or a corner.
    """
    rows, starts, ends = _stretches(mask)
    if not len(rows):
        return []

    firsts, numbers = numpy.unique(_labels(len(rows), *_touching(rows, starts, ends, mask.shape[1])),
                                   return_inverse=True)
    left, top = (numpy.full(len(firsts), max(mask.shape)) for _ in range(2))
    right, bottom = (numpy.zeros(len(firsts), int) for _ in range(2))
    numpy.minimum.at(left, numbers, starts)
    numpy.minimum.at(top, numbers, rows)
    numpy.maximum.at(right, numbers, ends)
    numpy.maximum.at(bottom, numbers, rows + 1)
    width, height = right - left, bottom - top
    fits = (width >= least[0]) & (height >= least[1]) & (width <= most[0]) & (height <= most[1])

    return list(zip(*(side[fits].tolist() for side in (left, top, right, bottom)), strict=True))


def _stretches(mask: numpy.ndarray) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
    """The row, the first column and the column after the last of every stretch of a row that is set."""
    padded = numpy.zeros((mask.shape[0], mask.shape[1] + 2), bool)
    padded[:, 1:-1] = mask
    places = numpy.flatnonzero(padded[:, 1:] != padded[:, :-1])
    rows, columns = numpy.divmod(places, padded.shape[1] - 1)

    return rows[::2], columns[::2], columns[1::2]


def _touching(rows: numpy.ndarray, starts: numpy.ndarray, ends: numpy.ndarray,
              width: int) -> tuple[numpy.ndarray, numpy.ndarray]:
    """Every two stretches that touch, one in the row above the other."""
    above = (rows - 1) * (width + 1)
    first = numpy.searchsorted(rows * (width + 1) + ends, above + starts, "left")
    after = numpy.searchsorted(rows * (width + 1) + starts, above + ends, "right")
    counts = numpy.maximum(after - first, 0)
    lower = numpy.repeat(numpy.arange(len(rows)), counts)
    before = numpy.cumsum(counts) - counts

    return numpy.arange(len(lower)) - before[lower] + first[lower], lower


def _labels(count: int, uppers: numpy.ndarray, lowers: numpy.ndarray) -> numpy.ndarray:
    """One number for all the stretches of a piece."""
    labels = numpy.arange(count)
    while (labels[uppers] != labels[lowers]).any():
        one, other = labels[uppers], labels[lowers]
        numpy.minimum.at(labels, numpy.maximum(one, other), numpy.minimum(one, other))
        while (labels[labels] != labels).any():
            labels = labels[labels]

    return labels
