from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from ..actions import Action
from ..moving import rules, telling
from ..result import DONE, STALE, STOPPED, TIMED, Result
from . import words
from .aiming import Aiming
from .enums import Outcome

if TYPE_CHECKING:
    from ..look import Picture
    from ..moving.dispatch import Host
    from ..steering.line import Course
    from ..steering.steering import Surface


def run(aiming: Aiming, host: Host, course: Course) -> Result:
    """Run one line that aims: `aim #N x y x y`, the point something turns around and the one it has to point to.

    Args:
        aiming: What aims in this request.
        host: What sends the keys.
        course: The line, and what is known of the window it is for.
    """
    action, element = course.action, course.snapshot.get(course.action.target)
    places = [rules.place_of(replace(action, start=point), element, host.point_origin) for point in action.points]
    if element is None or None in places:
        return Result(STALE, action.line(), words.OFF_THE_SURFACE)

    click = Action("press", target=action.target, start=action.start)
    may_click = rules.goes_at_once(click, course.snapshot, host)

    def wake() -> bool:
        return host._click(*places[0])

    aimed = aiming.aim(host, course.surface, places, wake if may_click else None)
    status = {Outcome.AIMED: DONE, Outcome.STOPPED: STOPPED}.get(aimed.outcome, STALE)

    return Result(status, action.line(), words.told(aimed, *action.points), fallback=TIMED)


def noted(aiming: Aiming, picture: Picture, surface: Surface, seconds: float) -> Picture:
    """The planner's copy of a picture, with where what is held can go, once something was aimed in the window.

    Args:
        aiming: What aims in this request.
        picture: The copy so far.
        surface: The window of the picture.
        seconds: How long it takes until the first line of a reply runs.
    """
    if picture.geometry is None or not aiming.is_known:
        return picture

    def line_of(points: Sequence[words.Named]) -> str:
        return Action("aim", target=picture.element_id, points=tuple(points)).line()

    note = aiming.note(surface, picture.geometry.frame[:2], line_of)
    if not note:
        return picture
    if not picture.motion_note:
        return telling.told(picture, [], seconds, note)

    return replace(picture, motion_note=f"{picture.motion_note} {note}")
