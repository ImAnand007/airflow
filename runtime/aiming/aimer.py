from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from math import cos, dist, radians, sin

from ..steering.enums import Outcome as Halt
from ..steering.field import cut, differs
from ..steering.pilot import Senses
from ..steering.schema import Look, Point
from .dial import Dial, Hub, between, dial_in, heading_to
from .discs import Disc, disc_at, disc_that_changed
from .enums import Outcome
from .learning import Learned, Pose, learned_from, poses_apart
from .limits import (APART_IN_DEGREES, CLOSE_ENOUGH_IN_DEGREES, EDGE_OF_A_HUB_IN_PIXELS, FEWEST_POSES, HUB_IN_PIXELS, KEYS_OF_THE_FIRST_ROWS,
                     LARGEST_REACH_IN_PIXELS, LEAST_CHANGED_BY_A_TURN, LEAST_REST_IN_SECONDS, LEFT, LONGEST_AIMING_IN_SECONDS,
                     LONGEST_REST_IN_SECONDS, MIDDLE_WITHIN_IN_PIXELS, MOST_KEYS_IN_A_ROW, MOST_LOOKS_MISSED, MOST_POSES,
                     NAMED_WITHIN_IN_PIXELS, POSES_BEFORE_IT_IS_NOT_ROUND, PAUSE_BETWEEN_KEYS_IN_SECONDS, PAUSE_BETWEEN_LOOKS_IN_SECONDS, RIGHT,
                     ROUND_WITHIN_IN_PIXELS, ROWS_WITH_NOTHING, SHARE_OF_A_STEP, STANDS_STILL_IN_DEGREES)
from .sight import Sight

HALTS = {Halt.STOPPED: Outcome.STOPPED, Halt.LOST: Outcome.LOST, Halt.UNSEEN: Outcome.UNSEEN}
SAME_MIDDLE_IN_PIXELS = 60.0         # two names of one point that something turns around: it was seen to turn
SHARE_OF_A_NEW_STEP = 0.5
OTHER = {LEFT: RIGHT, RIGHT: LEFT}


class Halted(Exception):
    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.name)
        self.outcome = outcome


@dataclass(frozen=True)
class Aimed:
    outcome: Outcome
    off: float | None = None         # how far from the point it is left, in degrees; to the right of it when positive
    instead: tuple[int, int] | None = None     # another point than the one asked for, as that way was no longer open


@dataclass
class Aimer:
    """Turns something with the arrow keys until it points where it is asked to."""

    senses: Senses
    dial: Dial | None = field(default=None, init=False)
    degrees_a_key: float = field(default=0.0, init=False)        # to the right with the right key; negative the other way
    _round: Disc | None = field(default=None, init=False)
    _hub: Hub | None = field(default=None, init=False)
    wake: Callable[[], bool] | None = field(default=None, init=False)     # clicks on it, when keys got nowhere
    _poses: list[Look] = field(default_factory=list, init=False)
    rested: Look | None = field(default=None, init=False)        # the last look in which it was seen at rest
    _missed: int = field(default=0, init=False)

    @property
    def middle(self) -> Disc | None:
        """What is drawn in the middle of what turned, when that is round: what it lets go, for the most part."""
        return self._round if self.dial is not None else None

    def aim(self, middle: Point, point: Point) -> Aimed:
        """Turn what turns around a middle until it points to a point, both in pixels of a look."""
        try:
            is_known = self.dial is not None and dist(middle, self.dial.middle) <= SAME_MIDDLE_IN_PIXELS
            aimed = self._turned_to(point) if is_known else None
            if aimed is None:                              # not known, or not where it was thought to be
                key = RIGHT if point[0] >= middle[0] else LEFT
                self.dial = self._learned(middle, key) or self._learned_again(middle, OTHER[key])
                aimed = self._turned_to(point) if self.dial is not None else None

            return aimed or Aimed(Outcome.NOTHING)
        except Halted as halted:
            return Aimed(halted.outcome)

    def _learned(self, middle: Point, key: str) -> Dial | None:
        """Turn it with a key until some poses are far enough apart to tell its tip from what is behind it."""
        poses = [Pose(self._at_rest(middle), 0)]
        drawn, hubs = disc_at(poses[0].look, middle), []
        rounds, rows_with_nothing = [drawn] if drawn is not None else [], 0
        for keys in KEYS_OF_THE_FIRST_ROWS:
            self._send(key, keys)
            look = self._at_rest(middle)
            is_nothing = not differs(look.colors, poses[-1].look.colors).any()
            if is_nothing and len(poses) == 1:
                rows_with_nothing += 1
                if rows_with_nothing == ROWS_WITH_NOTHING:
                    return None
                continue
            poses.append(Pose(look, keys if key == RIGHT else -keys))
            if len(poses) == 2:                                # the point may have been named beside it
                rounds += [disc] if (disc := disc_that_changed(poses[0].look, look, middle)) is not None else []
                hubs = [Hub(disc.middle, disc.radius + EDGE_OF_A_HUB_IN_PIXELS, ROUND_WITHIN_IN_PIXELS) for disc in rounds]
            is_not_round = not hubs or len(poses) >= POSES_BEFORE_IT_IS_NOT_ROUND
            learned = learned_from(poses, hubs + [Hub(middle, HUB_IN_PIXELS, NAMED_WITHIN_IN_PIXELS)] * is_not_round)
            if learned is not None:
                return self._keep(learned, [pose.look for pose in poses], rounds)

        return None

    def _keep(self, learned: Learned, looks: list[Look], rounds: list[Disc]) -> Dial:
        self._hub, self.degrees_a_key = learned.dial.hub, learned.degrees_a_key
        self._round = min((disc for disc in rounds if dist(disc.middle, learned.dial.middle) <= MIDDLE_WITHIN_IN_PIXELS),
                          key=lambda disc: dist(disc.middle, learned.dial.middle), default=None)
        self._poses = poses_apart(learned.dial, looks)

        return learned.dial

    def _learned_again(self, middle: Point, key: str) -> Dial | None:
        """Try once more to the other side, after a click for a drawing that takes keys only once it was clicked."""
        if self.wake is not None:
            self.wake()

        return self._learned(middle, key)

    def sight(self) -> Sight | None:
        """What is held as it was last seen at rest, and where it points; None when nothing round is held."""
        if self.middle is None or self.rested is None:
            return None

        heading = radians(self.dial.heading_in(self.rested) or 0.0)

        return Sight(self.rested, self.middle, (sin(heading), -cos(heading)))

    def _turned_to(self, point: Point) -> Aimed | None:
        """Turn it to a point; None when it is not seen where it should be, or does not turn as it was seen to."""
        wanted, until = heading_to(self.dial.middle, point), self.senses.clock() + LONGEST_AIMING_IN_SECONDS
        heading = self._heading()
        while heading is not None and self.senses.clock() < until:
            off = between(heading - wanted)
            if abs(off) <= max(CLOSE_ENOUGH_IN_DEGREES, SHARE_OF_A_STEP * abs(self.degrees_a_key)):
                return Aimed(Outcome.AIMED, off)

            keys = max(1, min(MOST_KEYS_IN_A_ROW, round(abs(off / self.degrees_a_key))))
            goes_right = (off < 0) == (self.degrees_a_key > 0)
            self._send(RIGHT if goes_right else LEFT, keys)
            was_at, before, heading = self.rested, heading, self._heading()
            if heading is None:
                break
            turned = between(heading - before)
            if abs(turned) <= STANDS_STILL_IN_DEGREES:
                return Aimed(Outcome.SHORT, between(heading - wanted)) if self._is_still(was_at) else None
            step = (turned if goes_right else -turned) / keys
            if step * self.degrees_a_key > 0:                  # at the end of its way it turns less than its keys ask
                self.degrees_a_key += SHARE_OF_A_NEW_STEP * (step - self.degrees_a_key)

        return Aimed(Outcome.LATE, between(heading - wanted)) if heading is not None else None

    def _is_still(self, before: Look | None) -> bool:
        """Whether nothing was drawn anew around the hub since a look, where it would have turned."""
        around = _around(self.dial.middle, self.dial.hub.radius + self.dial.length)
        changed = differs(cut(self.rested.colors, around), cut(before.colors, around))

        return float(changed.mean()) <= LEAST_CHANGED_BY_A_TURN

    def _heading(self) -> float | None:
        """Which way it points at rest; a pose that is apart from the ones before tells its middle better."""
        look = self._at_rest(self.dial.middle)
        heading = self.dial.heading_in(look)
        if heading is None:
            return None

        self.rested = look
        known = [self.dial.heading_in(pose) for pose in self._poses]
        is_apart = all(each is None or abs(between(each - heading)) >= APART_IN_DEGREES for each in known)
        if is_apart and len(self._poses) < MOST_POSES:
            self._poses = [*self._poses, look]
            if len(self._poses) >= FEWEST_POSES:
                self.dial = dial_in(self._poses, self._hub) or self.dial

        return self.dial.heading_in(look) or heading

    def _at_rest(self, middle: Point) -> Look:
        """The first look in which it does not turn any more."""
        began, last = self.senses.clock(), None
        while self.senses.clock() - began < LONGEST_REST_IN_SECONDS or last is None:
            look = self._look()
            is_same = look is not None and last is not None and not cut(differs(look.colors, last.colors), _around(middle, LARGEST_REACH_IN_PIXELS / 2)).any()
            if is_same and self.senses.clock() - began >= LEAST_REST_IN_SECONDS:
                return look
            last = look or last
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)

        return last

    def _look(self) -> Look | None:
        self._stop_when_halted()
        look = self.senses.look()
        self._missed = 0 if look is not None else self._missed + 1
        if self._missed >= MOST_LOOKS_MISSED:
            raise Halted(Outcome.UNSEEN)

        return look

    def _send(self, key: str, times: int) -> None:
        for _ in range(times):
            self._stop_when_halted()
            if not self.senses.press(key):
                raise Halted(Outcome.STOPPED)
            self.senses.rest(PAUSE_BETWEEN_KEYS_IN_SECONDS)

    def _stop_when_halted(self) -> None:
        halted = self.senses.halted()
        if halted is not None:
            raise Halted(HALTS.get(halted, Outcome.LOST))


def _around(middle: Point, reach: float) -> tuple[float, float, float, float]:
    return middle[0] - reach, middle[1] - reach, middle[0] + reach, middle[1] + reach
