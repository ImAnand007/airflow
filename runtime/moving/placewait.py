from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import numpy

from ..perception.capture import picture_of
from ..perception.schema import Region, View
from ..steering.eyes import CAPTURE_ERRORS
from .already import has_passed, heading_to, since_the_picture, turned_to
from .change import Change
from .enums import Ending
from .limits import (HALF_PLACE_ACROSS_IN_POINTS, HALF_PLACE_IN_POINTS, SECONDS_A_LOOK, SENDING_LAG_IN_SECONDS,
                     PlaceLimits)
from .reel import Shot
from .schema import Mover, Point
from .trap import Trap

if TYPE_CHECKING:
    from numpy import ndarray

    from ..picturescreen import PictureScreen
    from .identity import SameWindow
    from .pace import Pace

UNMET = {
    Ending.NEVER: "nothing changed at that point in {seconds:g} s",
    Ending.PASSED: "what moves there had already passed that point and goes away from it",
    Ending.RESTLESS: "what is drawn at that point changes all the time",
    Ending.UNSEEN: "that point cannot be watched in the window in front",
    Ending.LOST: "the window changed",
}


@dataclass(frozen=True)
class Scene:
    screen: PictureScreen
    view: View                      # the window of the picture: its number and its frame
    window: SameWindow
    shots: list[Shot]
    movers: tuple[Mover, ...]       # as they went in the picture; none once a line may have turned them
    pictured_at: float
    is_moving: bool
    follows_the_picture: bool       # nothing was sent since the picture, so what differs from it came by itself
    is_on_watch: bool = False       # the task waits for something that has not happened yet


@dataclass
class PlaceWaits:
    pace: Pace
    limits: PlaceLimits = PlaceLimits()
    unmet: str = field(default="", init=False)       # why the line that waited was not sent, once one was not
    has_come: bool = field(default=False, init=False)          # whether the last line waited for a place that changed
    _pending: Trap | None = field(default=None, init=False)
    _comer: Mover | None = field(default=None, init=False)     # what goes to the place, as it will be when it gets there
    _longest_in_seconds: float = field(default=0.0, init=False)
    _seconds_a_look: float = field(default=SECONDS_A_LOOK, init=False)

    @property
    def is_pending(self) -> bool:
        """Whether the next line waits for a place."""
        return self._pending is not None

    def begin(self) -> None:
        """Start a reply with nothing to wait for."""
        self.unmet, self.has_come, self._pending, self._comer = "", False, None, None

    def set(self, point: Point | None, scene: Scene | None) -> None:
        """Hold the next line until what is drawn at a point changes, and see how it is now.

        Args:
            point: The place, on the screen; None when the line names none.
            scene: What is known of the window it is in; None when no picture of it was taken.
        """
        if point is None or scene is None:
            self._pending = Trap(_sees_nothing, _sees_nothing, Change(has_carets=False, is_visited=False), self.pace,
                                 Ending.UNSEEN)
            return

        limits = self.limits
        quiet_in_seconds = limits.watched_in_seconds if scene.is_on_watch else limits.quiet_in_seconds
        self._longest_in_seconds = limits.moving_in_seconds if scene.is_moving else quiet_in_seconds
        self._pending = self._trap(point, scene)
        self._pending.arm()

    def comes(self, is_still_in_front: Callable[[], bool]) -> bool:
        """Wait for the place of the next line; False when nothing came there or the command was stopped."""
        trap, self._pending, self.has_come = self._pending, None, False
        if trap is None:
            return True

        ending = trap.spring(self._longest_in_seconds)
        self._seconds_a_look = trap.seconds_a_look or self._seconds_a_look
        if ending is Ending.CAME and not is_still_in_front():
            ending = Ending.LOST
        self.unmet = UNMET.get(ending, "").format(seconds=self._longest_in_seconds)

        self.has_come = ending is Ending.CAME

        return self.has_come

    def _trap(self, point: Point, scene: Scene) -> Trap:
        now, reach = self.pace.clock(), float(HALF_PLACE_IN_POINTS)
        comer = heading_to(scene.movers, point, reach, now) or turned_to(self._comer, point)
        self._comer = replace(comer, front=point) if comer is not None else None
        part = _part_around(point, comer, self._lag_in_seconds(), scene.view.frame)
        before = since_the_picture(scene.shots, scene.pictured_at, part, is_moving=scene.is_moving)
        is_told_before = scene.is_moving or scene.follows_the_picture
        ending = (Ending.PASSED if has_passed(scene.movers, point, reach, now)
                  else before.ending if is_told_before else None)

        return Trap(_looks_at(scene, part), scene.window.is_still,
                    Change(has_carets=not scene.is_moving, is_visited=before.is_visited), self.pace, ending)

    def _lag_in_seconds(self) -> float:
        """From something that gets to a place to the next line: half a look on average, the look and the event."""
        return 1.5 * self._seconds_a_look + SENDING_LAG_IN_SECONDS


def _sees_nothing() -> None:
    return None


def _part_around(point: Point, comer: Mover | None, lag: float, frame: Region) -> Region:
    """The small part of the screen to look at for a point, in whole points and inside the window.

    With what goes there known, the part is wide across its way, as the point was read off a picture, and it reaches the
    near edge of it just in time for the line to land with it at the point.
    """
    half_width = half_height = float(HALF_PLACE_IN_POINTS)
    x, y = point
    if comer is not None:
        (across, down), beyond = comer.way, HALF_PLACE_IN_POINTS - comer.speed * lag
        x, y = x + across * beyond, y + down * beyond
        half_width += abs(down) * HALF_PLACE_ACROSS_IN_POINTS
        half_height += abs(across) * HALF_PLACE_ACROSS_IN_POINTS

    left, width = _within(x, round(half_width), frame[0], frame[2])
    top, height = _within(y, round(half_height), frame[1], frame[3])

    return left, top, width, height


def _within(middle: float, half: int, first: float, length: float) -> tuple[float, float]:
    """Where a stretch around a point begins, moved to be inside the window, and how long it is."""
    begins = min(max(round(middle) - half, round(first)), round(first + length) - 2 * half)

    return float(begins), 2.0 * half


def _looks_at(scene: Scene, part: Region) -> Callable[[], ndarray | None]:
    def look() -> ndarray | None:
        try:
            captured = scene.screen.capture_part(scene.view.number, part)
            picture = picture_of(captured, part) if captured is not None else None
        except CAPTURE_ERRORS:
            return None

        return numpy.asarray(picture.convert("RGB"), dtype=numpy.int16) if picture is not None else None

    return look
