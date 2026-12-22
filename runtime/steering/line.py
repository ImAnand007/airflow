from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..actions import Action
from ..moving import rules
from ..result import DONE, STALE, STOPPED, TIMED, Result
from ..snapshot import Snapshot
from . import words
from .enums import Outcome
from .eyes import Eyes
from .schema import Ended, Point
from .steering import Steering, Surface

if TYPE_CHECKING:
    from ..moving.dispatch import Host
    from ..moving.identity import SameWindow


@dataclass(frozen=True)
class Course:
    action: Action
    snapshot: Snapshot               # the read the element of the line is of
    eyes: Eyes                       # on the window of the picture
    window: SameWindow


def run(steering: Steering, host: Host, course: Course) -> Result:
    """Run one line that steers: `steer #N x y`, with more points after it for a way through them.

    Args:
        steering: What steers in this request.
        host: What sends the keys.
        course: The line, and what is known of the window it is for.
    """
    action, element = course.action, course.snapshot.get(course.action.target)
    places = [rules.place_of(replace(action, start=point), element, host.point_origin) for point in action.points]
    if element is None or None in places:
        return Result(STALE, action.line(), words.OFF_THE_SURFACE)

    ended = steering.take(host, Surface(course.eyes, course.window, tuple(element.frame)), places)
    status = {Outcome.REACHED: DONE, Outcome.STOPPED: STOPPED}.get(ended[-1].outcome, STALE)

    return Result(status, action.line(), words.told(ended, action.points, _front(ended[-1], places[0], action.points[0])),
                  fallback=TIMED)


def _front(ended: Ended, place: Point, point: tuple[int, int]) -> tuple[int, int] | None:
    """Where the front is, counted as the points of the line are: from where the picture begins."""
    if ended.front is None:
        return None

    return round(ended.front[0] - place[0] + point[0]), round(ended.front[1] - place[1] + point[1])
