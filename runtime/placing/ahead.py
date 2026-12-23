from __future__ import annotations

from dataclasses import dataclass, field

import numpy

from ..moving.blobs import Blob, blobs_of
from ..steering.field import Box, Ground, around, commonest, cut
from ..steering.schema import Look
from .grid import space_around
from .limits import SMALLEST_CELL_IN_PIXELS
from .schema import Grid, Shape

WHOLE_LEVEL = 255
LARGEST_COLOR_ERROR = 40
LARGEST_SIZE_ERROR = 0.2             # between how wide and how high its cells are
LARGEST_CELL = 1.5                   # of the ones of the grid
REACH_IN_CELLS = 3.0
SMALLEST_PANEL_IN_CELLS = 2.0


@dataclass(frozen=True)
class _Panel:
    box: Box
    cell: float
    ground: Ground


@dataclass
class Ahead:
    """Reads what comes next, where the window shows it: found as the place that showed the last one before it came."""

    _panel: _Panel | None = field(default=None, init=False)

    @property
    def is_found(self) -> bool:
        return self._panel is not None

    def learn(self, before: Look, shape: Shape, tint: numpy.ndarray, grid: Grid) -> None:
        """Find where the thing that comes down now was shown while the one before it did.

        Args:
            before: A look at the window before it came.
            shape: How it is drawn now.
            tint: Its color.
            grid: Where it comes down, which is no place to look in.
        """
        alike = numpy.abs(before.colors - tint).max(axis=2) <= LARGEST_COLOR_ERROR
        cut(alike, (grid.left, grid.top, grid.left + grid.columns * grid.cell, grid.top + grid.rows * grid.cell))[:] = False
        shown = [(blob, cell) for blob in _things_in(alike) if (cell := _cell_of(blob, shape, grid.cell))
                 and _shape_in(cut(alike, _box(blob)), cell) == shape]
        if len(shown) == 1:                                        # two alike are no place to be sure of
            self._panel = _panel_around(before, *shown[0])

    def read(self, look: Look, cells: int) -> Shape | None:
        """What is shown there now, when it is of as many cells as all that came down; None when it cannot be told."""
        if self._panel is None:
            return None

        panel = self._panel
        covered = panel.ground.covers(cut(look.colors, panel.box))
        middle = covered.shape[1] / 2, covered.shape[0] / 2
        blobs = [blob for blob in _things_in(covered)
                 if min(blob.right - blob.left, blob.bottom - blob.top) > panel.cell / 2]
        near = min(blobs, key=lambda blob: max(abs(each - at) for each, at in zip(blob.center, middle, strict=True)), default=None)
        shape = _shape_in(cut(covered, _box(near)), panel.cell) if near is not None else None

        return shape if shape is not None and sum(map(sum, shape)) == cells else None


def _things_in(drawn: numpy.ndarray) -> list[Blob]:
    """What is drawn, with cells that have a gap of two pixels between them as one thing."""
    grown = drawn.copy()
    grown[:, 1:] |= drawn[:, :-1]
    grown[1:] |= grown[:-1].copy()

    return [Blob(blob.left, blob.top, blob.right - 1, blob.bottom - 1, blob.area)
            for blob in blobs_of(grown.astype(numpy.int16) * WHOLE_LEVEL, WHOLE_LEVEL)]


def _cell_of(blob: Blob, shape: Shape, most: float) -> float | None:
    """How large the cells of a drawing are if it is of this shape; None when it cannot be."""
    across, down = (blob.right - blob.left) / len(shape[0]), (blob.bottom - blob.top) / len(shape)
    is_square = abs(across - down) <= LARGEST_SIZE_ERROR * max(across, down)

    return (across + down) / 2 if is_square and SMALLEST_CELL_IN_PIXELS <= across <= LARGEST_CELL * most else None


def _shape_in(drawn: numpy.ndarray, cell: float) -> Shape:
    """The shape that is drawn, its cells of this size."""
    rows, columns = (max(1, round(length / cell)) for length in drawn.shape)
    down, across = ((numpy.arange(number) + 0.5) * length / number for number, length in zip((rows, columns), drawn.shape, strict=True))

    return tuple(tuple(bool(each) for each in line) for line in drawn[numpy.ix_(down.astype(int), across.astype(int))])


def _panel_around(look: Look, blob: Blob, cell: float) -> _Panel | None:
    reach = around(blob.center, REACH_IN_CELLS * cell, REACH_IN_CELLS * cell)
    ring = cut(look.colors, around(blob.center, (blob.right - blob.left) / 2 + cell / 2, (blob.bottom - blob.top) / 2 + cell / 2))
    ground = Ground(commonest(ring[numpy.r_[0:2, -2:0]]))
    sides = space_around(_box(blob), ~ground.covers(look.colors), reach)
    is_large = min(sides[2] - sides[0], sides[3] - sides[1]) >= SMALLEST_PANEL_IN_CELLS * cell

    return _Panel(sides, cell, ground) if is_large else None


def _box(blob: Blob) -> Box:
    return blob.left, blob.top, blob.right, blob.bottom
