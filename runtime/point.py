from __future__ import annotations

from . import surface
from .actions import Action
from .perception.regions import regions_for
from .snapshot import Snapshot


def find(origin: list[float] | None, frame: list[float] | None,
         point: tuple[int, int]) -> tuple[float, float] | None:
    """Find the screen point of a point counted from the picture corner or the element frame."""
    return surface.point_inside(origin or frame, point)


def mark_frame(action: Action, snapshot: Snapshot | None, origin: list[float] | None) -> list[float] | None:
    """Anchor a mark to its element or the same bounded point the visual guard checked."""
    if snapshot is None or action.target is None:
        return None
    element = snapshot.get(action.target)
    if element is None or element.offscreen:
        return None
    if action.start is None:
        return element.frame

    regions = regions_for(action, snapshot, origin)
    return list(regions[0]) if regions else None
