from __future__ import annotations

from statistics import fmean
from typing import TYPE_CHECKING

from ..actions import Action
from ..desktopstate.guard import StructuralReads
from ..moving.limits import FIRST_REPLY_IN_SECONDS, PlaceLimits
from ..moving.pace import Pace
from ..moving.rules import Hands
from ..moving.surface import MovingSurface
from ..snapshot import Snapshot
from ..steering.line import Course
from ..steering.steering import Surface
from . import line
from .placing import Placing

if TYPE_CHECKING:
    from ..look import Picture
    from ..moving.dispatch import Host
    from ..result import Result


A_PLACE = Action("place", target=0, points=((0, 0),))        # to ask whether a request may place at all


class PlacingSurface(MovingSurface):
    def __init__(self, pace: Pace, reads: StructuralReads | None, limits: PlaceLimits = PlaceLimits(),
                 hands: Hands | None = None) -> None:
        """Keep what a window that moves by itself allows, and place what comes down in one.

        Args:
            pace: The clock and the stop of the request.
            reads: What the watch of its window reads.
            limits: How long a wait for a place takes.
            hands: What may place with no line for it in an open-ended activity; None when the request may not act freely.
        """
        super().__init__(pace, reads, limits)
        self._placing = Placing(pace.stopped, lambda seconds: pace.reader.pump(seconds))
        self._hands = hands
        self._has_stepped = False                         # whether anything at all changed while a reply was planned

    @property
    def is_followed(self) -> bool:
        """Whether this Mac moves something in the window: it steers it, or places what comes down in it."""
        return super().is_followed or self._placing.is_known

    def first_look(self, picture: Picture | None, is_open_ended: bool) -> Picture | None:
        """The planner's copy of the picture, with what comes down in the window right now and where it fits."""
        told = super().first_look(picture, is_open_ended)
        self._has_stepped = self._has_stepped or self._drift.has_stepped
        may_come_down = self.is_moving or is_open_ended and self._has_stepped        # slow steps are not seen as motion
        if told is None or self._in_front is None or super().is_followed or not may_come_down:
            return told

        if is_open_ended and self._placing.hands is None:
            self._placing.hands = self._hands
        window = self._in_front.surface(self.pace.clock, self._in_front.view.frame)
        seconds = fmean(self._replies_in_seconds or (FIRST_REPLY_IN_SECONDS,))
        noted = line.noted(self._placing, told, line.Turn(window, self._planned_on, self._movers, seconds))
        self.is_moving = self.is_moving or self._placing.is_seen

        return noted

    def reply_begins(self) -> None:
        """Decide on what was seen before the first line of a reply; what comes down in slow steps goes on moving."""
        self._has_stepped = self._drift.has_stepped
        super().reply_begins()
        self.is_moving = self.is_moving or self._placing.is_seen

    def takes(self, action: Action, snapshot: Snapshot, hands: Hands) -> bool:
        """Whether a line goes out at its time; any that places nothing ends what is placed with no line for it."""
        if action.verb != "place":
            self._placing.let_go()

        return super().takes(action, snapshot, hands)

    def close(self) -> None:
        """Stop what goes on between two turns."""
        super().close()
        self._placing.let_go()

    def _keep_safe(self, surface: Surface) -> None:
        if not self._placing.is_known:
            super()._keep_safe(surface)

    def _run_here(self, host: Host, course: Course) -> Result:
        return line.run(self._placing, host, course) if course.action.verb == "place" else super()._run_here(host, course)
