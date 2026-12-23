from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy

if TYPE_CHECKING:
    from numpy import ndarray

MOST_RUNS = 1500             # more pieces than this is a scene that changes whole, and nothing to follow


@dataclass(frozen=True)
class Blob:
    left: float
    top: float
    right: float
    bottom: float
    area: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2


def blobs_of(difference: ndarray, least_level: int) -> list[Blob]:
    """The separate things of a view that differ from what is behind them, their edges to a part of a pixel.

    Args:
        difference: How much each pixel differs from what is behind.
        least_level: The least difference that counts.

    Returns:
        One blob for each thing; pieces a pixel apart are one thing. None when there are too many pieces to tell.
    """
    mask = difference >= least_level
    runs = _runs(grown(mask))
    if len(runs) > MOST_RUNS:
        return []

    boxes = defaultdict(list)
    for run, root in zip(runs, _roots(runs), strict=True):
        boxes[root].append(run)

    return [blob_in(difference, mask, _box_of(runs_of_one)) for runs_of_one in boxes.values()]


def grown(mask: ndarray) -> ndarray:
    """A mask with each pixel spread to the right and down, so that pieces a pixel apart touch."""
    wider = mask.copy()
    wider[:, 1:] |= mask[:, :-1]
    across = wider.copy()
    wider[1:] |= across[:-1]

    return wider


def _runs(mask: ndarray) -> list[tuple[int, int, int]]:
    """(row, first column, column after the last) of every stretch of a row that is set."""
    padded = numpy.zeros((mask.shape[0], mask.shape[1] + 2), numpy.int8)
    padded[:, 1:-1] = mask
    steps = numpy.diff(padded, axis=1)
    rows, starts = numpy.nonzero(steps == 1)
    ends = numpy.nonzero(steps == -1)[1]

    return list(zip(rows.tolist(), starts.tolist(), ends.tolist(), strict=True))


def _roots(runs: list[tuple[int, int, int]]) -> list[int]:
    """For each stretch, the first one of the thing it belongs to: those of two rows that touch are of one thing."""
    parents = list(range(len(runs)))

    def root(number: int) -> int:
        while parents[number] != number:
            parents[number] = parents[parents[number]]
            number = parents[number]

        return number

    above = 0
    for number, (row, start, end) in enumerate(runs):
        while runs[above][0] < row - 1:
            above += 1
        for other in range(above, number):
            if runs[other][0] != row - 1:
                break
            if runs[other][1] <= end and start <= runs[other][2]:
                parents[root(number)] = root(other)

    return [root(number) for number in range(len(runs))]


def _box_of(runs: list[tuple[int, int, int]]) -> tuple[int, int, int, int]:
    return min(run[1] for run in runs), runs[0][0], max(run[2] for run in runs), runs[-1][0] + 1


def blob_in(difference: ndarray, mask: ndarray, box: tuple[int, int, int, int]) -> Blob:
    """The thing in a box (left, top, right, bottom), its edges to a part of a pixel."""
    left, top, right, bottom = box
    part = numpy.where(mask[top:bottom, left:right], difference[top:bottom, left:right], 0).astype(numpy.float64)
    first_column, last_column = _edges(part.max(axis=0))
    first_row, last_row = _edges(part.max(axis=1))

    return Blob(left + first_column, top + first_row, left + last_column, top + last_row,
                float((part > 0).sum()))


def _edges(profile: ndarray) -> tuple[float, float]:
    """Where a thing begins and ends in a line of levels: a pixel it covers in part differs less than a whole one."""
    covered = profile / max(float(profile.max()), 1.0)
    shown = numpy.nonzero(covered)[0]
    if not len(shown):
        return 0.0, float(len(profile))

    first, last = int(shown[0]), int(shown[-1])

    return first + 1.0 - float(covered[first]), last + float(covered[last])
