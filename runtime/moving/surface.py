from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from ..desktopstate.guard import StructuralReads, visual_sink
from ..perception.capture import Source, start_watch
from ..perception.schema import View
from ..lookidentity import WINDOW_ROLE
from ..picturebudget import PictureContext
from ..snapshot import Snapshot
from . import rules
from .drift import Drift
from .limits import MOST_TURNS_ON_ONE_READ
from .pace import Pace

if TYPE_CHECKING:
    from ..actions import Action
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
        self._holds: Callable[[], bool] | None = None     # whether the window of this turn is still the one in front
        self._read: Snapshot | None = None                # what this turn was planned on, while only timed lines ran
        self._turns_on_one_read = 0

    def begin(self, snapshot: Snapshot, picture: Picture | None) -> None:
        """Start a turn on the picture its reply is asked on: the times of the reply count from it."""
        self._drift.begin(None)
        self._holds, self._read = None, snapshot

        observation = picture.observation if picture is not None else None
        self.pace.begin(self.pace.clock() if observation is None else observation.thumbnail.captured_at)

    def watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """The watch of a turn, which also tells whether the window moves while the planner thinks."""
        self._drift.begin(initial)
        self._holds = partial(screen.identity_holds, context)
        source = Source(context, initial, lambda _, view: self._drift.saw(view))

        return start_watch(screen, source, self.pace.stopped, on_visual_change=visual_sink(self._reads, context))

    def reply_begins(self) -> None:
        """Decide on what was seen before the first line of a reply: from here on, its own lines draw too."""
        moves = self._drift.moves()
        self.is_moving = self.is_moving if moves is None else moves

    def kept_read(self) -> Snapshot | None:
        """The read of the turn before, when only timed lines ran on its window: the next picture is taken right away.

        Its names may be some seconds old by then, so the tree is walked again on the turn after, and a line that names
        a control is checked on a fresh read as ever.
        """
        read, self._read = self._read, None
        is_kept = (read is not None and self.is_moving and self._turns_on_one_read < MOST_TURNS_ON_ONE_READ
                   and self.is_same_window())
        self._turns_on_one_read = self._turns_on_one_read + 1 if is_kept else 0
        if not is_kept:
            return None

        return replace(read, elements=[element for element in read.elements
                                       if not (element.seen and element.role == WINDOW_ROLE)])

    def takes(self, action: Action, snapshot: Snapshot, hands: rules.Hands) -> bool:
        """Whether a line goes out at its time with nothing read before or after it."""
        is_taken = self.is_moving and self._holds is not None and rules.goes_at_once(action, snapshot, hands)
        self._read = self._read if is_taken else None

        return is_taken

    def is_same_window(self) -> bool:
        """Whether the window, its page and its app are the ones the picture of this turn showed."""
        return self._holds is not None and self._holds()

    def arrive(self) -> bool:
        """Wait for the moment of the next line; False when the command was stopped."""
        return self.pace.arrive()

    def terms(self, is_at_once: bool) -> dict[str, MovingSurface]:
        """What the executor is given of this surface for one line: nothing when it runs with every check."""
        return {"moment": self} if is_at_once else {}
