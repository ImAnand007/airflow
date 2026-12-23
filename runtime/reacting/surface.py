from __future__ import annotations

from typing import TYPE_CHECKING

from ..aiming.surface import A_PLACE as A_PLACE, AimingSurface
from . import line
from .reacting import Reacting

if TYPE_CHECKING:
    from ..desktopstate.guard import StructuralReads
    from ..look import Picture
    from ..moving.dispatch import Host
    from ..moving.limits import PlaceLimits
    from ..moving.pace import Pace
    from ..moving.rules import Hands
    from ..result import Result
    from ..snapshot import Snapshot
    from ..steering.line import Course


class ReactingSurface(AimingSurface):
    def __init__(self, pace: Pace, reads: StructuralReads | None, limits: PlaceLimits,
                 hands: Hands | None = None) -> None:
        """Keep what a window that moves by itself allows, and click what shows up in it."""
        super().__init__(pace, reads, limits, hands)
        self._reacting = Reacting(pace.stopped, lambda seconds: pace.reader.pump(seconds))

    def begin(self, snapshot: Snapshot, picture: Picture | None) -> None:
        """Start a turn on the picture its reply is asked on, where the example of a line is."""
        super().begin(snapshot, picture)
        self._reacting.picture = picture

    def _run_here(self, host: Host, course: Course) -> Result:
        if course.action.verb != "hit":
            return super()._run_here(host, course)

        self._is_series = True                 # a click or another of these may come right under it
        self._read = None                      # it goes on for up to a minute, so the next turn reads the page again

        return line.run(self._reacting, host, course)
