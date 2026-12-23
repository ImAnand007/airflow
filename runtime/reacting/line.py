from __future__ import annotations

from typing import TYPE_CHECKING

from .. import ground
from ..actions import Action
from ..moving import rules
from ..result import DONE, STALE, STOPPED, TIMED, Result
from ..safety import classify
from . import words
from .enums import Outcome
from .order import order_of
from .reacting import Hand, Reacting, Task

if TYPE_CHECKING:
    from ..moving.dispatch import Host
    from ..perception.schema import Region
    from ..snapshot import Element, Snapshot
    from ..steering.line import Course
    from ..steering.schema import Point


def run(reacting: Reacting, host: Host, course: Course) -> Result:
    """Run one line that hits: `hit #N x y` for each thing like the one there, `hit #N x y green` for one surface.

    Args:
        reacting: What clicks in this request.
        host: What sends the clicks.
        course: The line, and what is known of the window it is for.
    """
    action, element = course.action, course.snapshot.get(course.action.target)
    places = [rules.place_of(Action("press", target=action.target, start=point), element, host.point_origin)
              for point in action.points]
    if element is None or None in places:
        return Result(STALE, action.line(), words.OFF_THE_SURFACE)

    order, risky = order_of(action), _with_a_risk(course.snapshot)

    def click(place: Point) -> bool:
        return host._click(*place, settle_s=0.0)

    def may_click(place: Point) -> bool:
        return not any(ground.inside(frame, place) for frame in risky)

    ended = reacting.hit(Hand(click, may_click), course.surface,
                         Task(order, places[0], _area(places, element), action.points[0]))
    status = DONE if ended.clicked else STALE
    status = STOPPED if ended.outcome is Outcome.STOPPED else status

    return Result(status, action.line(), words.told(ended, action.points[0], order.color), fallback=TIMED)


def _area(places: list[Point], element: Element) -> Region:
    """The box between the second and the third point of a line, or all of its element."""
    if len(places) < 3:
        return tuple(element.frame)

    (_, one, other) = places
    (left, right), (top, bottom) = sorted((one[0], other[0])), sorted((one[1], other[1]))

    return left, top, right - left, bottom - top


def _with_a_risk(snapshot: Snapshot) -> list[list[float]]:
    """Where the controls are that no click may land on by itself, whatever is drawn there."""
    return [element.frame for element in snapshot.elements
            if not element.offscreen and ground.is_frame(element.frame)
            and classify(Action("press", target=element.id), snapshot) is not None]
