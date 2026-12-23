from __future__ import annotations

from collections.abc import Sequence

import numpy

from ..moving.blobs import blobs_of
from ..steering.field import Box, Ground, commonest, cut, differs
from ..steering.schema import Look
from .limits import (FEWEST_COLUMNS, FEWEST_ROWS, LEAST_OPEN_SHARE, LEAST_SHARE_ON_THE_GRID, MOST_CHANGES_TRIED,
                     MOST_COLUMNS, MOST_SHARE_CHANGED, SMALLEST_CELL_IN_PIXELS)
from .schema import Grid

WHOLE_LEVEL = 255
SIZE_STEP_IN_PIXELS = 0.25
LEAST_OPEN_IN_PIXELS = 2
START_STEP_IN_PIXELS = 0.5
SLACK_IN_PIXELS = 1.0                # of an edge from its line, as a cell ends between two pixels
SLACK_IN_CELLS = 0.04
CLEARLY_LARGER = 1.5
WIDE_ENOUGH = 0.6                    # of the space, for its edges to tell the size better than its sides
SHARE_OF_A_LAST_CELL = 0.15          # that may be missing at the far side
Sides = tuple[int, int, int, int]        # left, top, right, bottom


def grids_in(looks: Sequence[Look], bounds: Box) -> list[tuple[Grid, Ground]]:
    """The spaces with a grid in which something changed between the last two looks, each with the color behind it.

    Args:
        looks: The last looks at the window, the oldest first, with something moving in them.
        bounds: The part of a look to search in.
    """
    before, now = looks[-2:]
    changed = differs(cut(before.colors, bounds), cut(now.colors, bounds))
    if not changed.size or changed.mean() > MOST_SHARE_CHANGED:          # another scene, which takes long to search for nothing
        return []

    left, top = max(0, round(bounds[0])), max(0, round(bounds[1]))
    blobs = sorted(blobs_of(changed.astype(numpy.int16) * WHOLE_LEVEL, WHOLE_LEVEL), key=lambda blob: -blob.area)
    spaces: dict[tuple[bytes, Sides], tuple[Ground, list[numpy.ndarray]]] = {}
    covered: dict[bytes, list[numpy.ndarray]] = {}
    for blob in blobs[:MOST_CHANGES_TRIED]:
        box = blob.left + left, blob.top + top, blob.right + left, blob.bottom + top
        for look in (before, now):
            ground = Ground(commonest(cut(look.colors, box)))
            color = ground.color.tobytes()
            covered[color] = covered.get(color) or [ground.covers(each.colors) for each in looks]
            spaces[color, space_around(box, ~covered[color][-1], bounds)] = ground, covered[color]

    return [(grid, ground) for (_, sides), (ground, shown) in spaces.items() if (grid := _grid_in(sides, shown)) is not None]


def _grid_in(sides: Sides, covered: Sequence[numpy.ndarray]) -> Grid | None:
    left, top, right, bottom = sides
    if right - left < FEWEST_COLUMNS * SMALLEST_CELL_IN_PIXELS or bottom - top < FEWEST_ROWS * SMALLEST_CELL_IN_PIXELS:
        return None

    inside = [each[top:bottom, left:right] for each in covered]
    across, down = sum(_edges(each) for each in inside), sum(_edges(each.T) for each in inside)
    resting = _edges(numpy.logical_and.reduce(inside).T)         # what goes down evenly has its edges anywhere
    lines = _lines(across, down, right - left) or _lines(across, resting, right - left)
    if lines is None:
        return None

    first_column, size = lines
    first_column -= size if first_column > size * (1 - SHARE_OF_A_LAST_CELL) else 0.0
    first_row = _first_line(resting if resting.any() else down, size, bottom - top)
    columns, rows = (int((length - first) / size + SHARE_OF_A_LAST_CELL)
                     for length, first in ((right - left, first_column), (bottom - top, first_row)))
    if not (FEWEST_COLUMNS <= columns <= MOST_COLUMNS and rows >= FEWEST_ROWS):
        return None

    return Grid(left + first_column, top + first_row, size, columns, rows)


def space_around(box: Box, is_open: numpy.ndarray, bounds: Box) -> Sides:
    """The sides of the open space around a box: each goes out while enough of the line past it is open."""
    sums = numpy.zeros((is_open.shape[0] + 1, is_open.shape[1] + 1), numpy.int32)
    sums[1:, 1:] = is_open.cumsum(axis=0, dtype=numpy.int32).cumsum(axis=1)
    furthest = [max(0, round(bounds[0])), max(0, round(bounds[1])),
                min(is_open.shape[1], round(bounds[2])), min(is_open.shape[0], round(bounds[3]))]
    sides = [round(side) for side in box]

    def has_open_line(side: int) -> bool:
        left, top, right, bottom = sides
        line = ((left - 1, top, left, bottom), (left, top - 1, right, top), (right, top, right + 1, bottom),
                (left, bottom, right, bottom + 1))[side]
        opened = int(sums[line[3], line[2]] - sums[line[1], line[2]] - sums[line[3], line[0]] + sums[line[1], line[0]])

        return opened >= max(LEAST_OPEN_IN_PIXELS, LEAST_OPEN_SHARE * max(line[2] - line[0], line[3] - line[1]))

    has_grown = True
    while has_grown:
        has_grown = False
        for side, step in enumerate((-1, -1, 1, 1)):
            if sides[side] != furthest[side] and has_open_line(side):
                sides[side] += step
                has_grown = True

    left, top, right, bottom = sides

    return left, top, right, bottom


def _edges(covered: numpy.ndarray) -> numpy.ndarray:
    """How much of an edge there is at each place across a picture."""
    return numpy.abs(numpy.diff(covered.astype(numpy.int8), axis=1, prepend=covered[:, :1])).sum(axis=0)


def _lines(across: numpy.ndarray, down: numpy.ndarray, width: int) -> tuple[float, float] | None:
    """Where the first line across is and how far apart they are, the largest cells that nearly all edges are on."""
    if not across.any():
        return None

    most = min(MOST_COLUMNS, int(width / SMALLEST_CELL_IN_PIXELS))
    whole = next((size for size in (width / columns for columns in range(FEWEST_COLUMNS, most + 1))
                  if _share_on(across, size) >= LEAST_SHARE_ON_THE_GRID
                  and _best_start(down, size)[0] >= LEAST_SHARE_ON_THE_GRID), None)
    smallest = SMALLEST_CELL_IN_PIXELS if whole is None else CLEARLY_LARGER * whole      # a part of a cell fills it too
    for size in numpy.arange(width / FEWEST_COLUMNS, smallest, -SIZE_STEP_IN_PIXELS):
        if all(_best_start(edges, size)[0] >= LEAST_SHARE_ON_THE_GRID for edges in (across, down)):
            return _fitted(across, float(size))

    if whole is None:
        return None

    return _fitted(across, whole) if _reach(across) >= WIDE_ENOUGH * width else (0.0, whole)


def _reach(edges: numpy.ndarray) -> int:
    places = numpy.nonzero(edges)[0]

    return int(places[-1] - places[0])


def _slack(size: float) -> float:
    return SLACK_IN_PIXELS + SLACK_IN_CELLS * size


def _share_on(edges: numpy.ndarray, size: float) -> float:
    """The share of the edges that is on lines this far apart, from the first place on."""
    return float(_shares(edges, size, numpy.zeros(1))[0])


def _shares(edges: numpy.ndarray, size: float, starts: numpy.ndarray) -> numpy.ndarray:
    places = numpy.nonzero(edges)[0]
    if not len(places):
        return numpy.ones(len(starts))

    weights = edges[places]
    apart = numpy.abs((places[None, :] - starts[:, None] + size / 2) % size - size / 2)

    return ((apart <= _slack(size)) * weights).sum(axis=1) / weights.sum()


def _best_start(edges: numpy.ndarray, size: float) -> tuple[float, float]:
    """The largest share of the edges on lines this far apart, and where the first is, in the middle of the best places."""
    starts = numpy.arange(0, size, START_STEP_IN_PIXELS)
    shares = _shares(edges, size, starts)
    best = starts[shares >= shares.max()]
    if best[-1] - best[0] > size / 2:                           # they go around the end of a cell
        best = numpy.where(best > size / 2, best - size, best)

    return float(shares.max()), float(best.mean())


def _first_line(edges: numpy.ndarray, size: float, length: int) -> float:
    """Where the first line is: at the side when the cells fill the space whole."""
    start = _best_start(edges, size)[1] if edges.any() else 0.0
    is_whole = abs(length - round(length / size) * size) <= _slack(size)
    is_at_the_side = min(start % size, size - start % size) <= _slack(size)

    return 0.0 if is_whole and is_at_the_side else start % size


def _fitted(edges: numpy.ndarray, size: float) -> tuple[float, float]:
    start, places = _best_start(edges, size)[1], numpy.nonzero(edges)[0]
    lines = numpy.round((places - start) / size)
    if len(set(lines.tolist())) > 1:
        size, start = (float(each) for each in numpy.polyfit(lines, places, 1, w=numpy.sqrt(edges[places])))

    return start % size, size
