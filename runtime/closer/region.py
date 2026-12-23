from __future__ import annotations

from typing import TYPE_CHECKING

from .. import ground
from ..perception.schema import Region

if TYPE_CHECKING:
    from ..actions import Action
    from ..pictureencoding import Picture
    from ..snapshot import Snapshot

AROUND_A_POINT_IN_POINTS = (240, 160)
SMALLEST_IN_POINTS = (60, 40)     # an icon alone says less than the icon with what is next to it


def asked_by(action: Action, snapshot: Snapshot, picture: Picture | None) -> Region | None:
    """The place of the screen that a look names, or None for one that names none.

    Args:
        action: `look #N`, `look #N x y` for what is around a point or `look #N x1 y1 x2 y2` for a part.
        snapshot: The read the reply was written on.
        picture: The picture it was written on, whose corner its points are counted from.
    """
    element = snapshot.get(action.target) if action.target is not None else None
    if action.start is None:
        return _of_size(element.frame) if element is not None and ground.is_frame(element.frame) else None

    origin = picture.geometry.frame if picture is not None and picture.geometry is not None else None
    origin = origin or (element.frame if element is not None else None)
    if not ground.is_frame(origin):
        return None

    return _of_size(_named(action, origin))


def _named(action: Action, origin: Region) -> Region:
    x, y = action.start
    if action.end is None:
        width, height = AROUND_A_POINT_IN_POINTS

        return origin[0] + x - width / 2, origin[1] + y - height / 2, width, height

    left, right = sorted((x, action.end[0]))
    top, bottom = sorted((y, action.end[1]))

    return origin[0] + left, origin[1] + top, right - left, bottom - top


def _of_size(region: Region) -> Region:
    """The region, with some of what is around it when it is very small."""
    left, top, width, height = region
    wide, high = max(width, SMALLEST_IN_POINTS[0]), max(height, SMALLEST_IN_POINTS[1])

    return left - (wide - width) / 2, top - (high - height) / 2, wide, high


def within(region: Region, shown: Region) -> tuple[int, int, int, int] | None:
    """The part of a region that a picture shows, in whole points from the corner of the picture; None for none of it."""
    left, top = max(region[0] - shown[0], 0), max(region[1] - shown[1], 0)
    right = min(region[0] + region[2] - shown[0], shown[2])
    bottom = min(region[1] + region[3] - shown[1], shown[3])
    if right - left < 1 or bottom - top < 1:
        return None

    return int(left), int(top), int(right) - int(left), int(bottom) - int(top)
