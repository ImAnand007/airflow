from __future__ import annotations

from collections import deque
from collections.abc import Collection
from dataclasses import dataclass, field, replace

import numpy

from ..steering.field import Box, Ground, differs
from ..steering.schema import Look
from .cells import (Cells, cells_at, columns_of, comes_down, count, highest, is_thick, middles, piece_of,
                    rows_of)
from .grid import grids_in
from .limits import LARGEST_SHIFT_IN_CELLS, LOOKS_BEFORE_READ_ANEW, LOOKS_FOR_A_GRID, LOOKS_KEPT_UNREAD, MOST_CELLS
from .pile import has_room, lands_at
from .schema import Grid, Piece, Scene

MOST_MISSING = 1                     # cells of the pile that a spark or a shine may hide
LEAST_SHARE, HALF, WHOLE_SHARE = 0.1, 0.5, 0.85     # of the middle of a cell that is drawn: not all, and it goes through it
DIMMED = (0.08, 0.85)                # how much of the color of a piece its shadow on the pile has
LARGEST_COLOR_ERROR = 40


@dataclass(frozen=True, eq=False)
class Drawn:
    rest: numpy.ndarray              # the cells that something is drawn on, but for what comes down
    new: numpy.ndarray               # and of those, the ones that the pile did not have before


@dataclass
class Reader:
    """Reads a drawing in which things come down onto a pile: the grid, what is on the pile, and what comes down."""

    grid: Grid | None = field(default=None, init=False)
    ground: Ground | None = field(default=None, init=False)
    piles: list[numpy.ndarray] = field(default_factory=list, init=False)   # what the pile may be by now, as it is known
    cells: int = field(default=0, init=False)                              # of the last thing that was seen whole
    tint: numpy.ndarray | None = field(default=None, init=False)          # the color of the last thing that came down
    unlike: int = field(default=0, init=False)     # looks in which something changed and nothing was seen to come down
    _unread: deque[Look] = field(default_factory=lambda: deque(maxlen=LOOKS_KEPT_UNREAD), init=False)
    _looks: deque[Look] = field(default_factory=lambda: deque(maxlen=LOOKS_FOR_A_GRID), init=False)

    @property
    def is_known(self) -> bool:
        """Whether the grid and the pile were read."""
        return self.grid is not None and bool(self.piles)

    def find(self, look: Look, bounds: Box) -> Scene | None:
        """Take in a look at a window that is not known yet; what it shows, once something was seen to come down."""
        self._looks.append(look)
        if len(self._looks) < 2:
            return None

        before, now = list(self._looks)[-2:]
        self.unlike += bool(differs(before.colors, now.colors).any())
        for grid, ground in grids_in(list(self._looks), bounds):
            self.grid, self.ground, self.piles = grid, ground, []
            first, second = self._first(before), self._first(now)
            if first is not None and second is not None and comes_down(first.piece, second.piece):
                self.piles, self.cells, self.unlike = [second.pile], count(second.piece.shape), 0
                self._looks.clear()
                return second
        self.grid = self.ground = None

        return None

    def read(self, look: Look) -> Scene | None:
        """What a look shows; None while it cannot be told, as when a row goes away."""
        covered = self._space_of(look)
        shares = self._shares(covered)
        filled = shares > HALF
        missing, _, number = min((int((pile & ~filled).sum()) + self._not_yet(look, pile), int((filled & ~pile).sum()), number)
                                 for number, pile in enumerate(self.piles))
        if missing > MOST_MISSING:
            return self._found_again(look)

        self._unread.clear()

        return replace(self._scene(look, covered, shares, self.piles[number]), has_landed=number > 0)

    def _found_again(self, look: Look) -> Scene | None:
        """What a look shows when the pile is not as it was thought to be: read anew once something comes down in it."""
        self._unread.append(look)
        if len(self._unread) < LOOKS_BEFORE_READ_ANEW:
            return None

        now = self._first(look)
        is_seen = now is not None and any((first := self._first(each)) is not None and comes_down(first.piece, now.piece)
                                          for each in self._unread)
        if not is_seen or self.cells and count(now.piece.shape) != self.cells:
            return None

        self.piles = [now.pile]
        self._unread.clear()

        return replace(now, has_landed=True)

    def _not_yet(self, look: Look, pile: numpy.ndarray) -> int:
        """How many cells of a pile that would be there by now show only the shadow of what comes down."""
        added = [(int(column), int(row)) for row, column in zip(*numpy.nonzero(pile & ~self.piles[0]), strict=True)]
        if not added or self.tint is None:
            return 0

        return sum(self._is_dimmed(look, self.tint, [cell]) for cell in added)

    def _first(self, look: Look) -> Scene | None:
        covered = self._space_of(look)
        shares = self._shares(covered)
        scene = self._scene(look, covered, shares, numpy.zeros(shares.shape, dtype=bool))
        if scene.piece is None or not has_room(scene.pile, scene.piece.shape, scene.piece.column, int(scene.piece.row) + 1):
            return None

        return scene

    def _scene(self, look: Look, covered: numpy.ndarray, shares: numpy.ndarray, pile: numpy.ndarray) -> Scene:
        """What comes down is the highest thing that is not of the pile; all the rest but its shadow is the pile now."""
        rest, loose = shares > WHOLE_SHARE, (shares > LEAST_SHARE) & ~pile
        cells, most = highest(loose), self.cells or MOST_CELLS
        piece = self._piece(covered, rest, cells) if cells else None
        if piece is not None and count(piece.shape) > most:       # what touches it is told from it by its color
            cells = self._of_one_color(look, cells, loose.shape)
            piece = self._piece(covered, rest, cells)
        if piece is None or not 0 < count(piece.shape) <= most:
            return Scene(look.at, rest, None)

        rest[rows_of(cells), columns_of(cells)] = False
        if self.cells and count(piece.shape) != self.cells and piece.row < 1:
            return Scene(look.at, pile, None)                      # it still comes in at the top
        self.tint = numpy.median(self._colors(look, cells_at(piece, piece.row)), axis=0)
        ghost = self._ghost(look, piece, cells, Drawn(rest, rest & ~pile))
        rest[rows_of(ghost), columns_of(ghost)] = False

        return Scene(look.at, rest, piece)

    def _of_one_color(self, look: Look, cells: Cells, size: tuple[int, int]) -> Cells:
        """The highest of these cells and those of its color that touch it."""
        places, first = sorted(cells), min(cells, key=lambda cell: (cell[1], cell[0]))
        apart = numpy.abs(self._colors(look, places) - self._colors(look, [first])).max(axis=1)
        alike = [place for place, levels in zip(places, apart, strict=True) if levels <= LARGEST_COLOR_ERROR]
        shown = numpy.zeros(size, dtype=bool)
        shown[rows_of(alike), columns_of(alike)] = True

        return highest(shown)

    def _space_of(self, look: Look) -> numpy.ndarray:
        """Where something is drawn over the ground, from the first row and column of the grid on."""
        grid = self.grid
        top, left = round(grid.top), round(grid.left)

        return self.ground.covers(look.colors[top:top + round(grid.rows * grid.cell) + 1,
                                              left:left + round(grid.columns * grid.cell) + 1])

    def _shares(self, covered: numpy.ndarray) -> numpy.ndarray:
        """How much of the middle of each cell has something drawn on it."""
        rows, columns = self.grid.rows, self.grid.columns
        sums = numpy.zeros((covered.shape[0] + 1, covered.shape[1] + 1), numpy.int32)
        sums[1:, 1:] = covered.cumsum(axis=0, dtype=numpy.int32).cumsum(axis=1)
        above, under = middles(rows, self.grid.cell, covered.shape[0])
        before, after = middles(columns, self.grid.cell, covered.shape[1])
        inside = sums[numpy.ix_(under, after)] - sums[numpy.ix_(above, after)] - sums[numpy.ix_(under, before)] \
            + sums[numpy.ix_(above, before)]
        sizes = numpy.outer(under - above, after - before)

        return inside / numpy.maximum(sizes, 1)

    def _piece(self, covered: numpy.ndarray, rest: numpy.ndarray, cells: Cells) -> Piece:
        """The shape and the place of what comes down, which may be between two rows or two columns."""
        size, columns, rows = self.grid.cell, [column for column, _ in cells], [row for _, row in cells]
        first_column, first_row = max(0, min(columns) - 1), max(0, min(rows) - 1)
        last_column, last_row = min(self.grid.columns, max(columns) + 2), min(self.grid.rows, max(rows) + 2)
        others = rest[first_row:last_row, first_column:last_column].copy()
        others[[row - first_row for row in rows], [column - first_column for column in columns]] = False
        around = covered[round(first_row * size):round(last_row * size), round(first_column * size):round(last_column * size)].copy()
        for row, column in zip(*numpy.nonzero(others), strict=True):
            around[max(0, round(row * size) - 1):round((row + 1) * size) + 1,
                   max(0, round(column * size) - 1):round((column + 1) * size) + 1] = False

        seen = around & is_thick(around)
        over, aside = numpy.nonzero(seen.any(axis=1))[0], numpy.nonzero(seen.any(axis=0))[0]
        if not len(over):
            return piece_of(cells)

        top, left = first_row + over[0] / size, first_column + aside[0] / size
        height, width = (max(1, round((each[-1] + 1 - each[0]) / size + 0.1)) for each in (over, aside))
        if abs(top - min(rows)) < LARGEST_SHIFT_IN_CELLS and abs(left - min(columns)) < LARGEST_SHIFT_IN_CELLS:
            return piece_of(cells)

        middles_down = numpy.minimum((over[0] + (numpy.arange(height) + 0.5) * size).astype(int), seen.shape[0] - 1)
        middles_across = numpy.minimum((aside[0] + (numpy.arange(width) + 0.5) * size).astype(int), seen.shape[1] - 1)
        shape = tuple(tuple(bool(each) for each in line) for line in seen[numpy.ix_(middles_down, middles_across)])

        return Piece(shape, round(left), top, is_between=abs(left - round(left)) > LARGEST_SHIFT_IN_CELLS)

    def _ghost(self, look: Look, piece: Piece, cells: Cells, drawn: Drawn) -> Cells:
        """The cells of the shadow that shows where a piece will land: its shape, dimmed, right where it would."""
        top = int(piece.row)
        for down in range(self.grid.rows - top - piece.height, 0, -1):     # near it only a part of its shadow is to be seen
            shadow = cells_at(piece, top + down) - cells
            if not shadow or any(not drawn.new[row, column] for column, row in shadow):
                continue
            without = drawn.rest.copy()
            without[rows_of(shadow), columns_of(shadow)] = False
            if lands_at(without, piece.shape, piece.column, top) == top + down and self._is_dimmed(look, self.tint, shadow):
                return shadow

        return frozenset()

    def _is_dimmed(self, look: Look, tint: numpy.ndarray, shadow: Collection[tuple[int, int]]) -> bool:
        shades, ground = self._colors(look, shadow), self.ground.color
        shade, full = numpy.median(shades, axis=0), tint - ground
        share = float((shade - ground) @ full / max(1.0, full @ full))
        is_even = (shades.max(axis=0) - shades.min(axis=0)).max() <= LARGEST_COLOR_ERROR

        return bool(is_even and DIMMED[0] <= share <= DIMMED[1]
                    and numpy.abs(ground + share * full - shade).max() <= LARGEST_COLOR_ERROR)

    def _colors(self, look: Look, cells: Collection[tuple[int, float]]) -> numpy.ndarray:
        grid = self.grid
        rows = [int(grid.top + (row + 0.5) * grid.cell) for _, row in cells]
        columns = [int(grid.left + (column + 0.5) * grid.cell) for column, _ in cells]

        return look.colors[rows, columns].astype(float)
