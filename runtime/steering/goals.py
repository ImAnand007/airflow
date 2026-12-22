from __future__ import annotations

import numpy

from ..moving.blobs import Blob, blobs_of
from .field import around, cut, differs
from .schema import Goal, Look, Point
from .track import Track

SNAP_IN_PIXELS = 7.0                 # a point read off a picture is this far from what it names at most
LARGEST_HALF_IN_PIXELS = 20.0        # more is a wall or a room, and not one thing to reach
LEAST_AREA_IN_PIXELS = 3.0
SHARE_THAT_CHANGED = 0.7
WHOLE_LEVEL = 255


def goal_at(point: Point, look: Look, covered: numpy.ndarray, mover: Track) -> Goal:
    """What is to be reached at a point: the small thing drawn there, or the point alone.

    Args:
        point: Where the planner says it is.
        look: The window as it is now.
        covered: Where something is drawn over the ground.
        mover: What has to get there, which may be right next to it.
    """
    others = covered & differs(look.colors, _color_at(mover.middle, look))
    near = _thing_at(point, others) or _thing_at(point, covered & _is_alike(point, look, covered)) or _thing_at(point, covered)
    if near is None:
        return Goal(point, (mover.width / 2, mover.width / 2))

    half_size = (near.right - near.left) / 2, (near.bottom - near.top) / 2

    box = around(near.center, *half_size)

    return Goal(near.center, half_size, colors=cut(look.colors, box).copy(), drawn=cut(covered, box).copy())


def has_changed(goal: Goal, look: Look) -> bool:
    """Whether what was drawn at a goal is not there any more: gone, or under something else."""
    if goal.colors is None or goal.drawn is None:
        return False

    is_other = differs(cut(look.colors, around(goal.place, *goal.half_size)), goal.colors)

    return float(is_other[goal.drawn].mean()) >= SHARE_THAT_CHANGED


def _thing_at(point: Point, shown: numpy.ndarray) -> Blob | None:
    """The small thing nearest to a point, among what is set; None when none is near."""
    reach = SNAP_IN_PIXELS + 2 * LARGEST_HALF_IN_PIXELS
    box = around(point, reach, reach)
    left, top = max(0, round(box[0])), max(0, round(box[1]))
    things = [_moved(blob, left, top) for blob in blobs_of(cut(shown, box).astype(numpy.int16) * WHOLE_LEVEL, WHOLE_LEVEL)
              if blob.area >= LEAST_AREA_IN_PIXELS and max(blob.right - blob.left, blob.bottom - blob.top)
              <= 2 * LARGEST_HALF_IN_PIXELS]
    near = min(things, key=lambda blob: _apart(blob, point), default=None)

    return near if near is not None and _apart(near, point) <= SNAP_IN_PIXELS else None


def _color_at(place: Point, look: Look) -> numpy.ndarray:
    rows, columns, _ = look.colors.shape

    return look.colors[min(rows - 1, max(0, int(place[1]))), min(columns - 1, max(0, int(place[0])))]


def _is_alike(point: Point, look: Look, covered: numpy.ndarray) -> numpy.ndarray:
    """Where the colors are those of what is drawn at a point: so a thing is told from
    a wall that touches it."""
    rows, columns = numpy.nonzero(cut(covered, around(point, SNAP_IN_PIXELS, SNAP_IN_PIXELS)))
    if not len(rows):
        return covered

    left, top = max(0, round(point[0] - SNAP_IN_PIXELS)), max(0, round(point[1] - SNAP_IN_PIXELS))
    nearest = ((columns + left + 0.5 - point[0]) ** 2 + (rows + top + 0.5 - point[1]) ** 2).argmin()

    return ~differs(look.colors, look.colors[rows[nearest] + top, columns[nearest] + left])


def _moved(blob: Blob, left: float, top: float) -> Blob:
    return Blob(blob.left + left, blob.top + top, blob.right + left, blob.bottom + top, blob.area)


def _apart(blob: Blob, point: Point) -> float:
    """How far a point is from the box of a thing."""
    across = max(blob.left - point[0], 0.0, point[0] - blob.right)
    down = max(blob.top - point[1], 0.0, point[1] - blob.bottom)

    return max(across, down)
