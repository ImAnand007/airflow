from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from statistics import fmean
from typing import TYPE_CHECKING

from ..desktopstate.guard import StructuralReads, visual_sink
from ..perception.capture import Source, start_watch
from ..perception.schema import View
from ..lookidentity import WINDOW_ROLE
from ..picturebudget import PictureContext, take_context
from ..snapshot import Snapshot
from . import rules, telling, words
from .between import BetweenTurns
from .drift import Drift
from .earlier import EarlierPictures
from .limits import MOST_TURNS_ON_ONE_READ, REPLIES_MEASURED, SENDING_IN_SECONDS
from .pace import Pace
from .reel import Reel

if TYPE_CHECKING:
    from ..actions import Action
    from ..binding import Binding
    from ..look import Picture
    from ..perception.watch import Watch
    from ..picturescreen import Captured, PictureScreen


class MovingSurface:
    def __init__(self, pace: Pace, reads: StructuralReads | None) -> None:
        """Keep, for one request, whether the window in front moves by itself and what that allows."""
        self.pace = pace
        self.is_moving = False
        self._reads = reads
        self._drift, self._earlier, self._reel = Drift(), EarlierPictures(), Reel()
        self._between = BetweenTurns(pace.clock, pace.stopped)
        self._holds: Callable[[], bool] | None = None     # whether the window of this turn is still the one in front
        self._shown: tuple[int, Binding] | None = None    # the process and the document the earlier pictures are of
        self._read: Snapshot | None = None                # what this turn was planned on, while only timed lines ran
        self._turns_on_one_read = 0
        self._replies_in_seconds: deque[float] = deque(maxlen=REPLIES_MEASURED)

    def begin(self, snapshot: Snapshot, picture: Picture | None) -> None:
        """Start a turn on the picture its reply is asked on: the times of the reply count from it."""
        self.close()
        self._drift.begin(None)
        self._holds, self._read = None, snapshot
        context = take_context(snapshot)
        shown = (context.pid, context.binding) if context is not None else None
        if shown != self._shown or not self.is_moving:
            self._earlier.clear()
        if shown != self._shown:
            self._reel.clear()
        self._shown = shown

        observation = picture.observation if picture is not None else None
        if observation is not None:
            self._reel.keep(observation)
        self.pace.begin(self.pace.clock() if observation is None else observation.thumbnail.captured_at)

    def told(self, picture: Picture) -> Picture:
        """The planner's copy of the picture, with what it needs to plan ahead when the window moves by itself."""
        if not self.is_moving:
            return picture

        has_room = picture.geometry is not None and not picture.has_trail
        earlier = self._earlier.before(self.pace.since, picture.geometry) if has_room else []
        seconds = fmean(self._replies_in_seconds) if self._replies_in_seconds else None
        measured = self._measured(picture, seconds) if seconds is not None and picture.geometry is not None else ""

        return telling.told(picture, earlier, seconds, measured)

    def watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """The watch of a turn, which also tells whether the window moves while the planner thinks."""
        self._drift.begin(initial)
        self._holds = partial(screen.identity_holds, context)
        source = Source(context, initial, partial(self._saw, context))
        self._between.watched(screen, source)

        return start_watch(screen, source, self.pace.stopped, on_visual_change=visual_sink(self._reads, context))

    def reply_begins(self) -> None:
        """Decide on what was seen before the first line of a reply: from here on, its own lines draw too."""
        moves = self._drift.moves()
        self.is_moving = self.is_moving if moves is None else moves
        self._replies_in_seconds.append(self.pace.clock() - self.pace.since + SENDING_IN_SECONDS)

    def kept_read(self) -> Snapshot | None:
        """The read of the turn before, when only timed lines ran on its window: the next picture is taken right away.

        Its names may be some seconds old by then, so the tree is walked again on the turn after, and a line that names
        a control is checked on a fresh read as ever.
        """
        if self.is_moving:
            self._between.begin()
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

    def close(self) -> None:
        """Stop what goes on between two turns."""
        self._between.close()

    def _measured(self, picture: Picture, seconds: float) -> str:
        from .measure import movers_in

        pictured_at = self.pace.since

        return words.of(movers_in(self._reel.shots()), picture.geometry.frame, pictured_at, pictured_at + seconds)

    def _saw(self, context: PictureContext, captured: Captured, view: View) -> None:
        if (context.pid, context.binding) != self._shown:
            return

        self._reel.keep(view)
        self._drift.saw(view)
        if self.is_moving or self._drift.moves():
            self._earlier.keep(captured, view)
