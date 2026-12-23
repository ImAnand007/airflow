from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .enums import Outcome

if TYPE_CHECKING:
    from numpy import ndarray

Shape = tuple[tuple[bool, ...], ...]     # row by row, from its top-left cell


@dataclass(frozen=True)
class Grid:
    left: float                      # in pixels of a look
    top: float
    cell: float
    columns: int
    rows: int

    def middle_of(self, column: int, width: int) -> float:
        """Where the middle of something this many columns wide is, with its left side at a column."""
        return self.left + (column + width / 2) * self.cell

    def column_at(self, x: float, width: int) -> int:
        """The column of the left side of something with its middle there, inside of the space."""
        return min(max(0, round((x - self.left) / self.cell - width / 2)), self.columns - width)


@dataclass(frozen=True)
class Piece:
    shape: Shape
    column: int                      # of its left side
    row: float                       # of its top, which may be between two rows
    is_between: bool = False         # on its way from one column to the next

    @property
    def width(self) -> int:
        return len(self.shape[0])

    @property
    def height(self) -> int:
        return len(self.shape)


@dataclass(frozen=True)
class Scene:
    at: float
    pile: ndarray                    # which cells are taken by what came down before, row by row from the top
    piece: Piece | None              # what comes down now
    has_landed: bool = False         # whether what came down before is a part of the pile by now


@dataclass(frozen=True)
class Place:
    x: float                         # where its middle goes, in pixels of a look
    turns: int                       # quarter turns to the right, from how it was drawn when it was told
    shape: Shape | None = None       # how it was drawn then, None for as it is


@dataclass(frozen=True)
class Ended:
    outcome: Outcome
    rows_gone: int = 0
    is_instead: bool = False         # placed where it fits best, as what the place was named for had landed


def turned(shape: Shape, times: int = 1) -> Shape:
    """A shape after some quarter turns to the right."""
    for _ in range(times % 4):
        shape = tuple(zip(*shape[::-1], strict=True))

    return shape


def turns_between(one: Shape, other: Shape) -> int | None:
    """The fewest quarter turns to the right from a shape to another one; None when it is not the same thing."""
    return next((times for times in range(4) if turned(one, times) == other), None)
