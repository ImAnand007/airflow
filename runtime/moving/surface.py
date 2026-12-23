from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from dataclasses import replace
from functools import partial
from statistics import fmean
from typing import TYPE_CHECKING

from ..desktopstate.guard import StructuralReads, visual_sink
from ..perception.capture import Source, start_watch
from ..perception.schema import View
from ..lookidentity import WINDOW_ROLE
from ..picturebudget import PictureContext, take_context
from ..progress.messages import CHANGES_SCREEN
from ..snapshot import Snapshot
from ..steering import line
from ..steering.steering import Steering, Surface
from . import placeless, rules, telling, words
from .between import BetweenTurns
from .drift import Drift
from .earlier import EarlierPictures
from .identity import SameWindow
from .infront import InFront
from .limits import (FIRST_MEASURE_IN_SECONDS, FIRST_REPLY_IN_SECONDS, MOST_TURNS_ON_ONE_READ,
                     MOST_TURNS_STEERED_ON_ONE_READ, REPLIES_MEASURED, SENDING_IN_SECONDS, PlaceLimits)
from .pace import Pace
from .placewait import PlaceWaits, Scene
from .reel import Reel

if TYPE_CHECKING:
    from ..actions import Action
    from ..binding import Binding
    from ..look import Picture
    from ..perception.watch import Watch
    from ..picturescreen import Captured, PictureScreen
    from ..result import Result
    from .dispatch import Host
    from .schema import Mover, Point


NOT_SENT = "not done: {reason}"
END_OF_REPLY = "what came after it"


class MovingSurface:
    def __init__(self, pace: Pace, reads: StructuralReads | None, limits: PlaceLimits = PlaceLimits()) -> None:
        """Keep, for one request, whether the window in front moves by itself and what that allows."""
        self.pace = pace
        self.is_moving = self._is_known = False           # nothing is known before the first look or the first reply
        self._reads = reads
        self._drift, self._earlier, self._reel = Drift(), EarlierPictures(), Reel()
        self._between = BetweenTurns(pace.clock, pace.stopped)
        self._places = PlaceWaits(pace, limits)
        self._steering = Steering(pace.stopped, lambda seconds: pace.reader.pump(seconds))
        self._astray = ""                                 # why what a line moved did not get where it was asked
        self._in_front: InFront | None = None             # the window this turn's picture is of, while it is watched
        self._is_series = self._has_sent = False          # whether this reply waits for a place; whether a line went out
        self._shown: tuple[int, Binding] | None = None    # the process and the document the earlier pictures are of
        self._pictured_at = 0.0
        self._goes_in_steps = self._is_open_ended = False     # as last measured; whether the request is an activity
        self._movers: tuple[Mover, ...] = ()              # what the planner was told of this turn's picture
        self._planned_on: Snapshot | None = None
        self._read: Snapshot | None = None                # what this turn was planned on, while only timed lines ran
        self._turns_on_one_read = 0
        self._replies_in_seconds: deque[float] = deque(maxlen=REPLIES_MEASURED)

    def begin(self, snapshot: Snapshot, picture: Picture | None) -> None:
        """Start a turn on the picture its reply is asked on: the times of the reply count from it."""
        self._between.close()
        self._drift.begin(None)
        self._in_front, self._read = None, snapshot
        self._is_series = self._has_sent = False
        self._planned_on, self._movers = snapshot, ()
        self._places.begin()
        self._astray = ""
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
        self._pictured_at = self.pace.clock() if observation is None else observation.thumbnail.captured_at
        self.pace.begin(self._pictured_at)

    def told(self, picture: Picture) -> Picture:
        """The planner's copy of the picture, with what it needs to plan ahead when the window moves by itself."""
        if not self.is_moving:
            return picture

        seconds = fmean(self._replies_in_seconds) if self._replies_in_seconds else None
        if self._steering.is_steered:
            return telling.told(picture, [], seconds, telling.STEERED)

        has_room = picture.geometry is not None and not picture.has_trail
        earlier = self._earlier.before(self.pace.since, picture.geometry) if has_room else []
        measured = self._measured(picture, seconds or FIRST_REPLY_IN_SECONDS) if picture.geometry is not None else ""
        self._goes_in_steps = words.tells_only_steps(measured) if measured else self._goes_in_steps
        stepped = telling.STEPPED if self._goes_in_steps and not measured else ""

        return telling.told(picture, earlier, seconds, measured or stepped)

    def first_look(self, picture: Picture | None, is_open_ended: bool) -> Picture | None:
        """Look at the window for a moment before the first reply of an open-ended task.

        What moves by itself asks for another plan and for the model that answers first, and a slow first reply there may
        already come too late.
        """
        self._is_open_ended = is_open_ended
        if picture is None or not is_open_ended or self._is_known or self._in_front is None:
            return picture

        self._is_known, self.is_moving = True, self._drift.is_seen(self.pace.watch_for)
        if self.is_moving:
            self.pace.watch_for(self._reel.movers, FIRST_MEASURE_IN_SECONDS)

        return self.told(picture)

    def watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """The watch of a turn, which also tells whether the window moves while the planner thinks."""
        self._drift.begin(initial)
        window = SameWindow(partial(screen.identity_holds, context), self.pace.clock)
        self._in_front = InFront(screen, context, initial, window)
        source = Source(context, initial, partial(self._saw, context))
        self._between.watched(screen, source)
        window.watch = start_watch(screen, source, self.pace.stopped, on_visual_change=visual_sink(self._reads, context))

        return window.watch

    def reply_begins(self) -> None:
        """Decide on what was seen before the first line of a reply: from here on, its own lines draw too."""
        self.is_moving, self._is_known = self._drift.moves_after_a_turn(self.is_moving), True
        self._replies_in_seconds.append(self.pace.clock() - self.pace.since + SENDING_IN_SECONDS)

    def kept_read(self) -> Snapshot | None:
        """The read of the turn before, when only timed lines ran on its window: the next picture is taken right away.

        Its names may be some seconds old by then, so the tree is walked again on the turn after, and a line that names
        a control is checked on a fresh read as ever.
        """
        is_steered = self.is_followed
        if self.is_moving and not is_steered:
            self._between.begin()
        if self._in_front is not None and self.is_moving and (is_steered or self._is_open_ended):
            self._keep_safe(self._in_front.surface(self.pace.clock, self._in_front.view.frame))
        read, self._read = self._read, None
        is_kept = (read is not None and self.is_moving
                   and self._turns_on_one_read < (MOST_TURNS_STEERED_ON_ONE_READ if is_steered else MOST_TURNS_ON_ONE_READ)
                   and self.is_same_window())
        self._turns_on_one_read = self._turns_on_one_read + 1 if is_kept else 0
        if not is_kept:
            return None

        return replace(read, elements=[each for each in read.elements if not (each.seen and each.role == WINDOW_ROLE)])

    def takes(self, action: Action, snapshot: Snapshot, hands: rules.Hands) -> bool:
        """Whether a line goes out at its time with nothing read before or after it."""
        if action.verb != "steer":
            self._steering.let_go()
        is_timed = (self.is_moving or self._is_series or action.verb in rules.KEYS_SENT_HERE) and self._in_front is not None
        is_taken = is_timed and rules.goes_at_once(action, snapshot, hands)
        self._read = self._read if is_taken else None
        if is_taken and action.verb == "key":
            self._steering.was_sent(action.text or "", hands)

        return is_taken

    def is_same_window(self) -> bool:
        """Whether the window, its page and its app are the ones the picture of this turn showed."""
        return self._in_front is not None and self._in_front.window.holds()

    @property
    def unmet(self) -> str:
        """Why a line that waited for a place was not sent, or one that steers got nowhere; empty when none was."""
        return self._places.unmet or self._astray

    def has_come(self) -> bool:
        """Whether the line that runs now waited for a place, and what is drawn there changed."""
        return self._places.has_come

    def holds(self, action: Action, history: list[str], *, is_on_watch: bool = False) -> bool:
        """Hold the next line for the seconds or the place a wait names; False when the reply ends there."""
        if not action.is_trap:
            return self.pace.holds(action.seconds, history, action.line())

        history.append(action.line())
        self._is_series = True
        self._places.set(self._place_of(action), self._scene(is_on_watch))

        return True

    def can_watch(self, action: Action) -> bool:
        """Whether a wait names a place of the window this turn's picture is of."""
        return action.is_trap and self._in_front is not None and self._place_of(action) is not None

    def arrive(self) -> bool:
        """Wait for the moment of the next line; False when it does not come, or the command was stopped."""
        is_going_on = self.pace.arrive() and self._places.comes(self._is_app_in_front)
        self.pace.since, self._has_sent = self.pace.clock(), True

        return is_going_on

    def steer(self, host: Host, action: Action, snapshot: Snapshot) -> Result:
        """Take what moves by itself to the points of a line with the arrow keys, and keep it safe after it."""
        surface = self._in_front.surface(self.pace.clock, tuple(snapshot.get(action.target).frame))
        result = self._run_here(host, line.Course(action, snapshot, surface))
        self._astray = "" if result.ok else result.detail
        self.is_moving = self.is_moving or self._steering.has_mover

        return result

    def lets(self, line: str, history: list[str]) -> bool:
        """Wait for the moment of a line that runs with every check; False when what it waits for does not come."""
        if self.arrive() or not self.unmet:
            return True

        history.append(f"{line}   -> {NOT_SENT.format(reason=self.unmet)}")

        return False

    def lines(self, plan: Iterator[Action], history: list[str]) -> Iterator[Action]:
        """The lines of a reply, which ends where one that sends nothing, as look, waits for a place and nothing comes."""
        for action in placeless.lines(plan, self._is_quiet):
            is_sent = action.verb in CHANGES_SCREEN and not action.finds_itself
            if self._places.is_pending and not is_sent and not self.lets(action.line(), history):
                return
            yield action

        if self._places.is_pending:
            self.lets(END_OF_REPLY, history)

    def _is_quiet(self) -> bool:
        return not (self.is_moving or self._drift.moves())

    def has_to_settle(self, was_at_once: bool) -> bool:
        """Whether the next turn waits for what a line did to show: not where the window never rests, nor for no line."""
        return not was_at_once or not (self.is_moving or self.unmet)

    def terms(self, is_at_once: bool) -> dict[str, MovingSurface]:
        """What the executor is given of this surface for one line: nothing when it runs with every check."""
        return {"moment": self} if is_at_once else {}

    def close(self) -> None:
        """Stop what goes on between two turns."""
        self._between.close()
        self._steering.let_go()

    @property
    def is_followed(self) -> bool:
        """Whether this Mac moves something in the window, whose picture has no time to wait for a walk of the tree."""
        return self._steering.is_steered

    def _keep_safe(self, surface: Surface) -> None:
        self._steering.watch_over(surface)

    def _run_here(self, host: Host, course: line.Course) -> Result:
        return line.run(self._steering, host, course)

    def _place_of(self, action: Action) -> Point | None:
        element = self._planned_on.get(action.target) if self._planned_on is not None else None

        return rules.place_of(action, element, None)

    def _is_app_in_front(self) -> bool:
        return self._in_front is not None and self._in_front.screen.has_app_in_front(self._in_front.context)

    def _scene(self, is_on_watch: bool) -> Scene | None:
        """What is known of the window when a wait for a place begins, None when no watch looks at it."""
        in_front = self._in_front
        if in_front is None:
            return None

        return Scene(in_front.screen, in_front.view, in_front.window, self._reel.shots(),
                     movers=(self._reel.movers() or self._movers) if self.is_moving and not self._has_sent else (),
                     pictured_at=self._pictured_at, is_moving=self.is_moving, follows_the_picture=not self._has_sent,
                     is_on_watch=is_on_watch)

    def _measured(self, picture: Picture, seconds: float) -> str:
        pictured_at, self._movers = self._pictured_at, self._reel.movers()

        return words.of(self._movers, picture.geometry.frame, pictured_at, pictured_at + seconds)

    def _saw(self, context: PictureContext, captured: Captured, view: View) -> None:
        if (context.pid, context.binding) != self._shown:
            return

        if self._in_front is not None:
            self._in_front.window.was_seen()
        self._reel.keep(view)
        self._drift.saw(view)
        if self.is_moving or self._drift.moves():
            self._earlier.keep(captured, view)
