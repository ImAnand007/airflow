from __future__ import annotations

from collections.abc import Callable
from functools import cache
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

    order = order_of(action)

    def click(place: Point) -> bool:
        return host._click(*place, settle_s=0.0)

    ended = reacting.hit(Hand(click, free_places(course.snapshot)), course.surface,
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


def free_places(snapshot: Snapshot) -> Callable[[Point], bool]:
    """Whether a place has no control with a risk, on which no click may land by itself, whatever is drawn there.

    Only the controls at a place are asked about, when it is clicked: to ask about all those of a long page takes
    longer than what comes up stays.
    """
    shown = [element for element in snapshot.elements if not element.offscreen and ground.is_frame(element.frame)]

    @cache
    def has_a_risk(target: int) -> bool:
        return classify(Action("press", target=target), snapshot) is not None

    def is_free(place: Point) -> bool:
        return not any(ground.inside(element.frame, place) and has_a_risk(element.id) for element in shown)

    return is_free
