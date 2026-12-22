from __future__ import annotations

from typing import TYPE_CHECKING

from ..desktopstate.guard import StructuralReads, visual_sink
from ..perception.capture import Source, start_watch
from ..perception.schema import View
from ..picturebudget import PictureContext
from .drift import Drift
from .pace import Pace

if TYPE_CHECKING:
    from ..look import Picture
    from ..perception.watch import Watch
    from ..picturescreen import PictureScreen


class MovingSurface:
    def __init__(self, pace: Pace, reads: StructuralReads | None) -> None:
        """Keep, for one request, whether the window in front moves by itself and what that allows."""
        self.pace = pace
        self.is_moving = False
        self._reads = reads
        self._drift = Drift()

    def begin(self, picture: Picture | None) -> None:
        """Start a turn on the picture its reply is asked on: the times of the reply count from it."""
        self._drift.begin(None)

        observation = picture.observation if picture is not None else None
        self.pace.begin(self.pace.clock() if observation is None else observation.thumbnail.captured_at)

    def watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """The watch of a turn, which also tells whether the window moves while the planner thinks."""
        self._drift.begin(initial)
        source = Source(context, initial, lambda _, view: self._drift.saw(view))

        return start_watch(screen, source, self.pace.stopped, on_visual_change=visual_sink(self._reads, context))

    def reply_begins(self) -> None:
        """Decide on what was seen before the first line of a reply: from here on, its own lines draw too."""
        moves = self._drift.moves()
        self.is_moving = self.is_moving if moves is None else moves
