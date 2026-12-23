from __future__ import annotations

from statistics import fmean
from typing import TYPE_CHECKING

from ..actions import Action
from ..desktopstate.guard import StructuralReads
from ..moving import rules
from ..moving.limits import FIRST_REPLY_IN_SECONDS, PlaceLimits
from ..moving.pace import Pace
from ..moving.rules import Hands
from ..placing.surface import A_PLACE as A_PLACE, PlacingSurface
from ..steering.line import Course
from . import line
from .aiming import Aiming

if TYPE_CHECKING:
    from ..look import Picture
    from ..moving.dispatch import Host
    from ..result import Result
    from ..snapshot import Snapshot


class AimingSurface(PlacingSurface):
    def __init__(self, pace: Pace, reads: StructuralReads | None, limits: PlaceLimits = PlaceLimits(),
                 hands: Hands | None = None) -> None:
        """Keep what a window that moves by itself allows, place what comes down in one and aim what turns in it."""
        super().__init__(pace, reads, limits, hands)
        self._aimed_with: tuple[Host | None, Snapshot | None] = None, None     # what sent the keys, on which read
        self._aiming = Aiming(pace.stopped, lambda seconds: pace.reader.pump(seconds))

    @property
    def is_followed(self) -> bool:
        """Whether this Mac moves something in the window."""
        return super().is_followed or self._aiming.is_known

    def first_look(self, picture: Picture | None, is_open_ended: bool) -> Picture | None:
        """The planner's copy of the picture, with where what is held in the window can go once it was aimed."""
        if not self._aiming.is_known:
            return super().first_look(picture, is_open_ended)
        if picture is None or self._in_front is None:
            return picture

        window = self._in_front.surface(self.pace.clock, self._in_front.view.frame)

        return line.noted(self._aiming, picture, window, fmean(self._replies_in_seconds or (FIRST_REPLY_IN_SECONDS,)))

    def takes(self, action: Action, snapshot: Snapshot, hands: Hands) -> bool:
        """Whether a line goes out at its time; the key after one that aims may be the one that lets go."""
        is_taken = super().takes(action, snapshot, hands)
        if is_taken and action.verb == "key":
            self._aiming.was_sent(action.text or "")

        return is_taken

    def has_to_settle(self, was_at_once: bool) -> bool:
        """Whether the next turn waits for what a line did to show; the key that lets go is seen to do it, or another is."""
        hands, snapshot = self._aimed_with
        if hands is not None and was_at_once:
            with hands.focus_acting():
                self._aiming.make_it_go(lambda key: self._may_send(key, snapshot, hands) and hands._press(key))

        return super().has_to_settle(was_at_once)

    @staticmethod
    def _may_send(key: str, snapshot: Snapshot, hands: Host) -> bool:
        return rules.goes_at_once(Action("key", text=key), snapshot, hands)

    def _run_here(self, host: Host, course: Course) -> Result:
        if course.action.verb != "aim":
            return super()._run_here(host, course)

        self._aimed_with = host, course.snapshot
        self._is_series = True                 # the key that lets go comes right after it

        return line.run(self._aiming, host, course)
