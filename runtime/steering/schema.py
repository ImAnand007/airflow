from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .enums import Outcome

if TYPE_CHECKING:
    from numpy import ndarray

Point = tuple[float, float]          # in pixels of a look, from its top-left corner, unless it says otherwise
Way = tuple[int, int]                # one step along an axis: right is (1, 0) and down is (0, 1)
WAYS: dict[Way, str] = {(1, 0): "right", (-1, 0): "left", (0, 1): "down", (0, -1): "up"}


@dataclass(frozen=True)
class Look:
    at: float
    colors: ndarray                  # row by row, three levels a pixel


@dataclass(frozen=True)
class Goal:
    place: Point
    half_size: Point
    colors: ndarray | None = None    # of its box, when something small is drawn there and it is not only a point
    drawn: ndarray | None = None     # which pixels of its box are of it

    @property
    def is_drawn(self) -> bool:
        """Whether it is a thing, and not only a point."""
        return self.drawn is not None


@dataclass(frozen=True)
class Turn:
    place: Point
    way: Way


@dataclass(frozen=True)
class Ended:
    outcome: Outcome
    front: Point | None = None
    way: Way | None = None

    def at(self, front: Point) -> Ended:
        """The same ending with its front in the points of something else."""
        return replace(self, front=front)


def along(point: Point, way: Way) -> float:
    """How far a point is along a way."""
    return point[0] * way[0] + point[1] * way[1]


def across(point: Point, way: Way) -> float:
    """How far a point is along the other axis."""
    return point[0] * abs(way[1]) + point[1] * abs(way[0])


def moved(point: Point, way: Way, distance: float) -> Point:
    """The point at a distance from another one."""
    return point[0] + way[0] * distance, point[1] + way[1] * distance
