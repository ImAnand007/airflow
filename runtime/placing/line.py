from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..actions import Action
from ..moving import rules, telling
from ..result import DONE, STALE, STOPPED, TIMED, Result
from . import words
from .enums import Outcome
from .limits import LET_GO
from .placing import Placing

if TYPE_CHECKING:
    from ..look import Picture
    from ..moving.dispatch import Host
    from ..moving.schema import Mover
    from ..snapshot import Snapshot
    from ..steering.line import Course
    from ..steering.steering import Surface


@dataclass(frozen=True)
class Turn:
    surface: Surface                 # the window of its picture
    snapshot: Snapshot               # the read it is planned on
    movers: tuple[Mover, ...]        # what was measured to move in it
    seconds: float                   # until the first line of its reply runs


def run(placing: Placing, host: Host, course: Course) -> Result:
    """Run one line that places: `place #N x turns`, with another pair after it for what comes down next.

    Args:
        placing: What places in this request.
        host: What sends the keys.
        course: The line, and what is known of the window it is for.
    """
    action, element = course.action, course.snapshot.get(course.action.target)
    places = [rules.place_across(x, element, host.point_origin) for x, _ in action.points]
    if element is None or None in places:
        return Result(STALE, action.line(), words.OFF_THE_SURFACE)

    turns = [each for _, each in action.points]
    ended = placing.take(host, course.surface, [(place[0], each) for place, each in zip(places, turns, strict=True)])
    is_done = len(ended) == len(places) and ended[-1].outcome is Outcome.LANDED
    status = DONE if is_done else STOPPED if ended[-1].outcome is Outcome.STOPPED else STALE

    return Result(status, action.line(), words.told(ended, action.points, placing.pile), fallback=TIMED)


def noted(placing: Placing, picture: Picture, turn: Turn) -> Picture:
    """The planner's copy of a picture, with what comes down in the window as it is now and the lines that place it.

    Args:
        placing: What places in this request.
        picture: The copy so far.
        turn: The window of the picture, and what is known of it.
    """
    goes_aside = bool(turn.movers) and all(abs(each.velocity[0]) > abs(each.velocity[1]) for each in turn.movers)
    if picture.geometry is None or (goes_aside and not placing.is_known):
        return picture

    is_free = placing.hands is None or rules.goes_at_once(Action("key", text=LET_GO), turn.snapshot, placing.hands)
    if not is_free:
        placing.hands = None             # a text field or a dialog came up: no key goes out with no line for it

    def line_of(places: Sequence[tuple[int, int]]) -> str:
        return Action("place", target=picture.element_id, points=tuple(places)).line()

    note = placing.note(turn.surface, picture.geometry.frame[0], line_of, turn.seconds)
    if not note:
        return picture
    if not picture.motion_note:
        return telling.told(picture, [], turn.seconds, note)

    return replace(picture, motion_note=f"{picture.motion_note} {note}")
