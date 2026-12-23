from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import TYPE_CHECKING

from .aiming.aiming import Aiming
from .errors import BrainError
from .failuretrace import record
from .moving import rules, telling
from .moving.surface import MovingSurface
from .placing.placing import Placing
from .reacting.reacting import Reacting
from .reacting.surface import ReactingSurface
from .result import FAILED, STOPPED, Result
from .steering.steering import Steering, Surface
from .wordwait.hold import WordWaits

if TYPE_CHECKING:
    from .actions import Action
    from .look import Picture
    from .moving.dispatch import Host
    from .perception.schema import View
    from .perception.watch import Watch
    from .picturebudget import PictureContext
    from .picturescreen import PictureScreen
    from .revision import Reply
    from .snapshot import Snapshot

BROKE_OFF = ("this Mac failed in the middle of it, so part of it may have happened, and it can no longer {verb} in "
             "this task: send keys, clicks and waits yourself")
NO_LONGER = "this Mac failed at it before and can no longer {verb} in this task: send keys, clicks and waits yourself"
WAIT_FAILED = "{line}   -> not waited: this Mac failed to watch for it, so the lines under it did not run"
NO_MOMENT = "this Mac failed to tell when to send it"


class SturdySurface(ReactingSurface):
    """What a window that moves by itself allows, where a fault costs one line and what broke is not used again."""

    _broken: frozenset[str] = frozenset()        # the lines this Mac no longer takes in this request

    def begin(self, snapshot: Snapshot, picture: Picture | None) -> None:
        """Start a turn; one that cannot be watched is an ordinary one."""
        self._drop_what_broke()
        try:
            super().begin(snapshot, picture)
        except Exception as error:  # noqa: BLE001
            record("moving", error)
            self._in_front = self._read = None
            self.pace.begin(self.pace.clock())

    def told(self, picture: Picture) -> Picture:
        """The planner's copy of the picture, with what this Mac no longer does in the window."""
        copy = self._or(picture, lambda: super(SturdySurface, self).told(picture))
        lost = " ".join(telling.CANNOT.format(verb=verb) for verb in sorted(self._broken))

        return replace(copy, motion_note=f"{copy.motion_note} {lost}".strip()) if lost else copy

    def first_look(self, picture: Picture | None, is_open_ended: bool) -> Picture | None:
        """The planner's copy with what was read of the window; what fails to read it is not asked again."""
        try:
            is_whole = "place" not in self._broken or self._aiming.is_known
            return (super().first_look(picture, is_open_ended) if is_whole
                    else MovingSurface.first_look(self, picture, is_open_ended))
        except Exception as error:  # noqa: BLE001
            self._gives_up("aim" if self._aiming.is_known else "place", error)
            return picture

    def watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """The watch of a turn, a plain one when the window cannot be followed."""
        from .perception.capture import Source, start_watch

        try:
            return super().watch(screen, context, initial)
        except Exception as error:  # noqa: BLE001
            record("moving", error)
            self._in_front = None

            return start_watch(screen, Source(context, initial), self.pace.stopped)

    def reply_begins(self) -> None:
        """Decide whether the window moves; what was known before stands when that fails."""
        self._or(None, super().reply_begins)

    def kept_read(self) -> Snapshot | None:
        """The read of the turn before, None when it has to be taken again."""
        return self._or(None, super().kept_read)

    def takes(self, action: Action, snapshot: Snapshot, hands: rules.Hands) -> bool:
        """Whether a line goes out at its time; with every check when that cannot be told."""
        return self._or(False, lambda: super(SturdySurface, self).takes(action, snapshot, hands))

    def can_watch(self, action: Action) -> bool:
        """Whether a wait names a place that can be watched."""
        return self._or(False, lambda: super(SturdySurface, self).can_watch(action))

    def holds(self, action: Action, history: list[str], *, is_on_watch: bool = False) -> bool:
        """Hold the next line; the reply ends there when that fails, as it was not to run before."""
        try:
            return super().holds(action, history, is_on_watch=is_on_watch)
        except Exception as error:  # noqa: BLE001
            record("wait", error)
            history.append(WAIT_FAILED.format(line=action.line()))

            return False

    def arrive(self) -> bool:
        """Wait for the moment of the next line; it is not sent when that moment cannot be told."""
        try:
            return super().arrive()
        except Exception as error:  # noqa: BLE001
            record("wait", error)
            self._astray = NO_MOMENT

            return False

    def has_to_settle(self, was_at_once: bool) -> bool:
        """Whether the next turn waits for what a line did to show."""
        return self._or(True, lambda: super(SturdySurface, self).has_to_settle(was_at_once), verb="aim")

    def steer(self, host: Host, action: Action, snapshot: Snapshot) -> Result:
        """Run one line of what this Mac moves by itself; one that fails is the last of its kind in the request."""
        if action.verb in self._broken:
            return Result(FAILED, action.line(), NO_LONGER.format(verb=action.verb))

        try:
            return super().steer(host, action, snapshot)
        except Exception as error:  # noqa: BLE001
            self._gives_up(action.verb, error)
            self._astray = BROKE_OFF.format(verb=action.verb)

            return Result(STOPPED if self.pace.stopped() else FAILED, action.line(), self._astray)

    def close(self) -> None:
        """Stop what goes on between two turns, each part also when another one cannot be stopped."""
        self._or(None, self._between.close)
        self._stop_moving()

    def _keep_safe(self, surface: Surface) -> None:
        self._drop_what_broke()
        if "steer" not in self._broken:
            super()._keep_safe(surface)

    def _drop_what_broke(self) -> None:
        """Take no more lines of what failed on its own thread, between two lines."""
        for verb, loop in (("steer", self._steering), ("place", self._placing)):
            if loop.fault is not None:
                self._gives_up(verb, loop.fault)

    def _gives_up(self, verb: str, error: Exception) -> None:
        """Take no more lines of a kind in this request, and forget all that was known for them."""
        record(verb, error)
        self._broken |= {verb}
        self._stop_moving()
        stopped, rest = self.pace.stopped, self.pace.reader.pump
        if verb == "steer":
            self._steering = Steering(stopped, rest)
        elif verb == "place":
            self._placing = Placing(stopped, rest)
        elif verb == "hit":
            self._reacting = Reacting(stopped, rest)
        else:
            self._aiming, self._aimed_with = Aiming(stopped, rest), (None, None)

    def _stop_moving(self) -> None:
        for let_go in (self._steering.let_go, self._placing.let_go):
            self._or(None, let_go)

    def _or[Given](self, otherwise: Given, attempt: Callable[[], Given], verb: str = "") -> Given:
        """What an attempt gives, or something else when it fails."""
        try:
            return attempt()
        except Exception as error:  # noqa: BLE001 - what watches a window may cost what it was asked, never the task
            if verb:
                self._gives_up(verb, error)
            else:
                record("moving", error)

            return otherwise


class SturdyWords(WordWaits):
    """The waits for words of a request, where one that fails ends its reply and nothing under it runs."""

    def hold(self, action: Action, plan: Iterator[Action], reply: Reply, now: Snapshot, *,
             has_acted: bool) -> Snapshot | None:
        """Hold the lines under a wait until its words come; None when the reply ends here."""
        try:
            return super().hold(action, plan, reply, now, has_acted=has_acted)
        except BrainError:
            raise
        except Exception as error:  # noqa: BLE001
            record("wait words", error)
            self.history.append(WAIT_FAILED.format(line=action.line()))

            return None
