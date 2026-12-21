from __future__ import annotations

from . import surface


def find(origin: list[float] | None, frame: list[float] | None,
         point: tuple[int, int]) -> tuple[float, float] | None:
    """Find the screen point of a point counted from the picture corner or the element frame."""
    return surface.point_inside(origin or frame, point)
