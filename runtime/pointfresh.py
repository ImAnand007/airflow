from __future__ import annotations

import base64
from dataclasses import dataclass, replace
from io import BytesIO
from typing import TYPE_CHECKING

from .actions import Action
from .frames.encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, grayscale_thumbnail
from .frames.gate import ChangeGate
from .frames.policy import policy_for
from .frames.schema import Thumbnail
from .longtask import signature
from .look import Picture, PictureRequest
from .revision import is_same_window
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND, pictured_frame

if TYPE_CHECKING:
    from PIL import Image

POINT_LINE_VERBS = ("press", "open", "menu", "drag")
SURFACE_FRAME_TOLERANCE_IN_POINTS = 2.0
THUMBNAIL_CAPTURED_AT = 0.0
# How far around a line's points the picture is compared: a change elsewhere does not drop the line.
REGION_REACH_IN_POINTS = 24


@dataclass(frozen=True)
class PointLine:
    action: Action
    planned: Snapshot | None
    fresh: Snapshot
    picture: Picture | None
    pictures: PictureRequest | None


def revive_point_line(line: PointLine) -> Action | None:
    """A point line planned on a picture, kept on a fresh read when its surface is unchanged.

    A point line names a place inside a surface a picture showed, whether the picture is of that
    surface or of the whole window. The ids of a live page shift between reads, so the line is kept
    only when the surface is the same element, it did not move or resize, and the pixels around the
    line's points did not change.

    Args:
        line: The line, the read and picture it was planned on, the fresh read, and the request
            that can take one fresh capture of the same window.

    Returns:
        The line with its surface id remapped to the fresh read, or None when it is stale.
    """
    if line.action.start is None or line.action.verb not in POINT_LINE_VERBS or line.action.target is None:
        return None
    if line.picture is None or line.planned is None or not is_same_window(line.planned, line.fresh):
        return None
    if pictured_frame(line.planned, line.picture) is None:
        return None

    before = line.planned.get(line.action.target)
    if before is None or before.kind != SURFACE_KIND:
        return None

    # The capture goes first: a picture of a whole window adds its element to the read it is taken on.
    taken = line.pictures.take(line.fresh) if line.pictures is not None else None
    after = _same_surface_in(before, line.fresh)
    if after is None or not _pixels_unchanged(line, taken, after):
        return None

    return replace(line.action, target=after.id)


def is_same_surface(before: Element, after: Element) -> bool:
    """Whether a fresh read names the same surface, by its live element or by its place."""
    if (before.role, before.kind) != (after.role, after.kind) or not is_same_frame(before.frame, after.frame):
        return False

    if before.handle is not None and after.handle is not None:
        return before.handle == after.handle

    return before.handle is None and after.handle is None


def is_same_frame(before: list | None, after: list | None) -> bool:
    """Whether two reads put the surface in the same place and size, within a point of read noise."""
    if before is None or after is None or len(before) != len(after):
        return False

    return all(abs(left - right) <= SURFACE_FRAME_TOLERANCE_IN_POINTS for left, right in zip(before, after))


def _same_surface_in(before: Element, fresh: Snapshot) -> Element | None:
    return next((element for element in fresh.elements if is_same_surface(before, element)), None)


def _pixels_unchanged(line: PointLine, taken: Picture | None, surface: Element) -> bool:
    if taken is None:
        return signature(line.planned) == signature(line.fresh)
    if not is_same_frame(pictured_frame(line.planned, line.picture), pictured_frame(line.fresh, taken)):
        return False
    if taken.element_id == surface.id:
        return not _changed(line.picture, taken)

    return not _changed(line.picture, taken, _region(line.picture, line.action))


def _region(picture: Picture, action: Action) -> tuple[int, int, int, int]:
    """The pictured box around a line's points, clamped to the picture."""
    xs = [point[0] for point in (action.start, action.end) if point is not None]
    ys = [point[1] for point in (action.start, action.end) if point is not None]
    left = _within(min(xs) - REGION_REACH_IN_POINTS, picture.width)
    top = _within(min(ys) - REGION_REACH_IN_POINTS, picture.height)
    right = _within(max(xs) + REGION_REACH_IN_POINTS, picture.width)
    bottom = _within(max(ys) + REGION_REACH_IN_POINTS, picture.height)

    return left, top, max(left + 1, right), max(top + 1, bottom)


def _within(value: float, edge: int) -> int:
    """A picture coordinate kept inside [0, edge - 1] so a crop never leaves the image."""
    return max(0, min(int(value), edge - 1))


def _changed(before: Picture, after: Picture, box: tuple[int, int, int, int] | None = None) -> bool:
    first, second = _thumbnail(before, box), _thumbnail(after, box)
    if first is None or second is None:
        return True

    gate = ChangeGate(policy_for())
    gate.decide(first)      # the first picture becomes what the gate compares the next one against

    return gate.decide(second).should_keep


def _thumbnail(picture: Picture, box: tuple[int, int, int, int] | None = None) -> Thumbnail | None:
    image = _open(picture)
    if image is None:
        return None
    if box is not None:
        image = image.crop(box)

    return grayscale_thumbnail(image, DEFAULT_THUMBNAIL_LONGEST_EDGE, THUMBNAIL_CAPTURED_AT)


def _open(picture: Picture) -> Image | None:
    from PIL import Image

    try:
        encoded = base64.b64decode(picture.data_url.partition(",")[2], validate=True)
        with Image.open(BytesIO(encoded)) as image:
            return image.convert("RGB")
    except (OSError, ValueError):
        return None
