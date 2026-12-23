from __future__ import annotations

from dataclasses import dataclass, field

from ..steering.enums import Outcome as Halt
from ..steering.field import cut, differs
from ..steering.pilot import Senses
from ..steering.schema import Look, Point
from .dial import Dial, between, dial_in, heading_to
from .discs import Disc, disc_at, disc_that_changed
from .enums import Outcome
from .limits import (CLOSE_ENOUGH_IN_DEGREES, FEWEST_POSES, KEYS_OF_A_FIRST_ROW, LARGEST_REACH_IN_PIXELS,
                     LEAST_REST_IN_SECONDS, LEFT, LONGEST_AIMING_IN_SECONDS, LONGEST_REST_IN_SECONDS, MOST_FIRST_ROWS,
                     MOST_KEYS_IN_A_ROW, MOST_LOOKS_MISSED, MOST_POSES, MOST_ROWS_WITH_NOTHING, NAMED_WITHIN_IN_PIXELS,
                     PAUSE_BETWEEN_KEYS_IN_SECONDS, PAUSE_BETWEEN_LOOKS_IN_SECONDS, RIGHT, ROUND_WITHIN_IN_PIXELS, SHARE_OF_A_STEP, STANDS_STILL_IN_DEGREES,
                     WIDE_ENOUGH_IN_DEGREES)

HALTS = {Halt.STOPPED: Outcome.STOPPED, Halt.LOST: Outcome.LOST, Halt.UNSEEN: Outcome.UNSEEN}
SAME_MIDDLE_IN_PIXELS = 60.0         # two names of one point that something turns around: it was seen to turn
SHARE_OF_A_NEW_STEP = 0.5
APART_IN_DEGREES = 18.0              # two poses closer than this hide the same part of what is behind the tip
OTHER = {LEFT: RIGHT, RIGHT: LEFT}


class Halted(Exception):
    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.name)
        self.outcome = outcome


@dataclass(frozen=True)
class Aimed:
    outcome: Outcome
    off: float | None = None         # how far from the point it is left, in degrees; to the right of it when positive


@dataclass
class Aimer:
    """Turns something with the arrow keys until it points where it is asked to."""

    senses: Senses
    dial: Dial | None = field(default=None, init=False)
    degrees_a_key: float = field(default=0.0, init=False)        # to the right with the right key; negative the other way
    _round: Disc | None = field(default=None, init=False)
    _named: Point = field(default=(0.0, 0.0), init=False)
    _poses: list[Look] = field(default_factory=list, init=False)
    _missed: int = field(default=0, init=False)

    @property
    def middle(self) -> Disc | None:
        """What is drawn in the middle of what turned, when that is round: what it lets go, for the most part."""
        return self._round if self.dial is not None else None

    def aim(self, middle: Point, point: Point) -> Aimed:
        """Turn what turns around a middle until it points to a point, both in pixels of a look."""
        try:
            is_other = max(abs(middle[0] - self._named[0]), abs(middle[1] - self._named[1])) > SAME_MIDDLE_IN_PIXELS
            if self.dial is None or is_other:
                self.dial = None
                self.dial = self._learned(middle, point)

            return self._turned_to(point) if self.dial is not None else Aimed(Outcome.NOTHING)
        except Halted as halted:
            return Aimed(halted.outcome)

    def _learned(self, middle: Point, point: Point) -> Dial | None:
        """Turn it towards the point until some poses are far enough apart to tell its tip from what is behind it."""
        looks = [self._at_rest(middle)]
        self._round = disc_at(looks[0], middle)
        self._named = self._round.middle if self._round is not None else middle
        key, nothing, sent = RIGHT if point[0] >= middle[0] else LEFT, 0, 0
        for _ in range(MOST_FIRST_ROWS):
            self._send(key, KEYS_OF_A_FIRST_ROW)
            look = self._at_rest(middle)
            if len(looks) == 1:                                # the point may have been named beside it
                self._round = disc_that_changed(looks[0], look, middle) or self._round
                middle = self._named = self._round.middle if self._round is not None else middle
            if not cut(differs(look.colors, looks[-1].colors), _around(middle)).any():
                nothing += 1
                if nothing >= 2 * MOST_ROWS_WITH_NOTHING:
                    return None
                key = OTHER[key] if nothing == MOST_ROWS_WITH_NOTHING else key
                continue
            sent += KEYS_OF_A_FIRST_ROW if key == RIGHT else -KEYS_OF_A_FIRST_ROW
            looks.append(look)
            dial = self._dial_of(looks)
            turned = _turned_in(dial, looks) if dial is not None else 0.0
            if abs(turned) >= WIDE_ENOUGH_IN_DEGREES and sent:
                self._poses, self.degrees_a_key = _apart(dial, looks), turned / sent
                return self._dial_of(self._poses) or dial

        return None

    def _dial_of(self, looks: list[Look]) -> Dial | None:
        within = NAMED_WITHIN_IN_PIXELS if self._round is None else ROUND_WITHIN_IN_PIXELS

        reach = self.dial.reach if self.dial is not None else None

        return dial_in(looks, self._named, within, reach) if len(looks) >= FEWEST_POSES else None

    def _turned_to(self, point: Point) -> Aimed:
        wanted, until = heading_to(self.dial.middle, point), self.senses.clock() + LONGEST_AIMING_IN_SECONDS
        heading = self._heading()
        while self.senses.clock() < until:
            off = between(heading - wanted)
            if abs(off) <= max(CLOSE_ENOUGH_IN_DEGREES, SHARE_OF_A_STEP * abs(self.degrees_a_key)):
                return Aimed(Outcome.AIMED, off)

            keys = max(1, min(MOST_KEYS_IN_A_ROW, round(abs(off / self.degrees_a_key))))
            goes_right = (off < 0) == (self.degrees_a_key > 0)
            self._send(RIGHT if goes_right else LEFT, keys)
            before, heading = heading, self._heading()
            turned = between(heading - before)
            if abs(turned) <= STANDS_STILL_IN_DEGREES:
                return Aimed(Outcome.SHORT, between(heading - wanted))
            step = (turned if goes_right else -turned) / keys
            if step * self.degrees_a_key > 0:                  # at the end of its way it turns less than its keys ask
                self.degrees_a_key += SHARE_OF_A_NEW_STEP * (step - self.degrees_a_key)

        return Aimed(Outcome.LATE, between(heading - wanted))

    def _heading(self) -> float:
        """Which way it points at rest; a pose that is apart from the ones before tells its middle better."""
        look = self._at_rest(self.dial.middle)
        heading = self.dial.heading_in(look)
        if heading is None:
            self.dial = None                                   # something else is drawn there now: it is learned again
            raise Halted(Outcome.NOTHING)

        known = [self.dial.heading_in(pose) for pose in self._poses]
        is_apart = all(each is None or abs(between(each - heading)) >= APART_IN_DEGREES for each in known)
        if is_apart and len(self._poses) < MOST_POSES:
            self._poses = [*self._poses, look]
            self.dial = self._dial_of(self._poses) or self.dial

        return self.dial.heading_in(look) or heading

    def _at_rest(self, middle: Point) -> Look:
        """The first look in which it does not turn any more."""
        began, last = self.senses.clock(), None
        while self.senses.clock() - began < LONGEST_REST_IN_SECONDS or last is None:
            look = self._look()
            is_same = look is not None and last is not None and not cut(differs(look.colors, last.colors), _around(middle)).any()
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


def _apart(dial: Dial, looks: list[Look]) -> list[Look]:
    """The looks in which it points clearly elsewhere than in the ones before: together they show what is behind it."""
    kept: list[tuple[float, Look]] = []
    for look in looks:
        heading = dial.heading_in(look)
        if heading is not None and all(abs(between(heading - other)) >= APART_IN_DEGREES for other, _ in kept):
            kept.append((heading, look))

    return [look for _, look in kept]


def _turned_in(dial: Dial, looks: list[Look]) -> float:
    """How far to the right it turned in all from the first look to the last; 0 unless each look shows it further on."""
    headings = [dial.heading_in(look) for look in looks]
    if None in headings:
        return 0.0

    turns = [between(after - before) for before, after in zip(headings, headings[1:], strict=False)]

    return sum(turns) if all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns) else 0.0


def _around(middle: Point) -> tuple[float, float, float, float]:
    """Where its tip may be; something else that moves further away is no reason to wait."""
    reach = LARGEST_REACH_IN_PIXELS / 2

    return middle[0] - reach, middle[1] - reach, middle[0] + reach, middle[1] + reach
