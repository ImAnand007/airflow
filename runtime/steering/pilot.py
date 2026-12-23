from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy

from .enums import Outcome
from .field import Box, Ground, Walls, around, cut, differs
from .finder import Finder
from .goals import goal_at, has_changed
from .helm import PLANNING_IN_SECONDS, Helm
from .limits import (LATEST_KEY_IN_WIDTHS, LONGEST_AHEAD_IN_SECONDS, LONGEST_CLOSED_IN_SECONDS, LONGEST_LEG_IN_SECONDS, LONGEST_SEARCH_IN_SECONDS,
                     LONGEST_UNSEEN_IN_SECONDS, MOST_KEYS_UNANSWERED, MOST_LOOKS_MISSED, PAUSE_BETWEEN_LOOKS_IN_SECONDS, PAUSE_WHEN_KEEPING_IN_SECONDS)
from .schema import WAYS, Ended, Goal, Look, Point, Turn, Way
from .track import Track

LONGEST_OVER_IN_SECONDS = 0.3        # past what is drawn at a goal, which stays: it is a place, and it was reached
NEAR_IN_WIDTHS = 1.5
APART_IN_WIDTHS = 3.0                # closer than this, two are the same one
MAY_BE_DEAF = frozenset({Outcome.CLOSED, Outcome.LATE, Outcome.STILL})
FEWEST_KEYS_UNANSWERED = 2
OVER_IN_WIDTHS = 0.35                # aside of the middle of what is drawn there: more, and it went by next to it
SLACK_IN_LOOKS = 3.0


@dataclass(frozen=True)
class Senses:
    look: Callable[[], Look | None]
    press: Callable[[str], bool]
    clock: Callable[[], float]
    rest: Callable[[float], None]
    halted: Callable[[], Outcome | None]     # why it has to end now, when it has to
    bounds: Box                              # where it may go, in pixels of a look


@dataclass
class Pilot:
    senses: Senses
    finder: Finder = field(default_factory=Finder)
    helm: Helm = field(default_factory=Helm)
    tracks: list[Track] = field(default_factory=list, init=False)     # the one that is steered first
    last_way: Way | None = field(default=None, init=False)            # of the last key that somebody else sent
    has_answered: bool = field(default=False, init=False)             # whether a key turned it
    _ground: Ground | None = field(default=None, init=False)
    _last: Look | None = field(default=None, init=False)
    _covered: numpy.ndarray | None = field(default=None, init=False)
    _missed: int = field(default=0, init=False)

    def take_to(self, point: Point) -> Ended:
        """Steer what moves by itself to a point of the window."""
        self._begin()
        halted = self._find()
        if halted is not None:
            return self._ended(halted)

        goal = goal_at(point, self._last, self._covered, self.tracks[0])
        clock, began = self.senses.clock, self.senses.clock()
        closed_at = over_since = None
        while clock() - began < LONGEST_LEG_IN_SECONDS:
            outcome = self._observe() or self._arrival(goal, over_since)
            if outcome is not None:
                return self._ended(outcome)
            over_since = over_since or (clock() if self._is_over(goal) else None)
            is_open = self._steer(goal)
            closed_at = None if is_open else closed_at or clock()
            if closed_at is not None and clock() - closed_at > LONGEST_CLOSED_IN_SECONDS:
                return self._ended(Outcome.CLOSED)

        return self._ended(Outcome.LATE)

    def keep(self, seconds: float) -> Ended:
        """Keep it off what is in its way for some time, going nowhere, and what comes after it when it is gone."""
        self._begin()
        until, outcome = self.senses.clock() + seconds, None
        while outcome is None and self.senses.clock() < until:
            outcome = self._find() if not self.tracks else self._observe()
            if not self._is_known():
                return self._ended(outcome or Outcome.NOTHING)
            if outcome is None:
                self._steer(None)
                self.senses.rest(PAUSE_WHEN_KEEPING_IN_SECONDS)
            elif outcome is Outcome.STILL:
                self._ended(outcome)
                outcome = None

        return self._ended(outcome or Outcome.LATE)

    def _is_known(self) -> bool:
        """Whether what was found is known to turn with the keys: it did, or it goes the way of the last one sent."""
        if not self.has_answered:
            self.tracks = [track for track in self.tracks if track.way == self.last_way or track.turned_at is not None]

        return self.has_answered or bool(self.tracks)

    def _ended(self, outcome: Outcome) -> Ended:
        if not self.tracks:
            return Ended(outcome)

        track = self.tracks[0]
        if outcome is Outcome.STILL:
            self.tracks, self.finder = [], Finder()
        if outcome in MAY_BE_DEAF and not self.has_answered and self.helm.unanswered >= FEWEST_KEYS_UNANSWERED:
            outcome = Outcome.DEAF

        return Ended(outcome, track.front, track.way)

    def _begin(self) -> None:
        """Forget what was seen when nothing was looked at for a while: it is somewhere else by now."""
        self.helm.begin()
        if self._last is not None and self.senses.clock() - self._last.at > LONGEST_UNSEEN_IN_SECONDS:
            self.tracks, self.finder = [], Finder()

    def _find(self) -> Outcome | None:
        """Find what moves, when it is not known from before; why it cannot be steered, otherwise."""
        until = self.senses.clock() + LONGEST_SEARCH_IN_SECONDS
        while not self.tracks:
            if self.senses.clock() >= until:
                return Outcome.NOTHING
            halted = self._look()
            if halted is not None:
                return halted
            self._seek()
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)

        self._covered = self._ground.covers(self._last.colors)

        return None

    def _seek(self) -> None:
        """Take in what else moves over the same ground: any of it may be the one that answers to the keys."""
        self.finder.see(self._last)
        for track, ground in self.finder.found():
            self._ground = self._ground if self.tracks else ground
            is_new = all(max(abs(track.middle[0] - each.middle[0]), abs(track.middle[1] - each.middle[1]))
                         > APART_IN_WIDTHS * each.width for each in self.tracks)
            if is_new and not self._ground.covers(ground.color[None, None]).any():
                self.tracks.append(track)

    def _look(self) -> Outcome | None:
        halted = self.senses.halted()
        if halted is not None:
            return halted

        began = self.senses.clock()
        look = self.senses.look()
        self.helm.looked(self.senses.clock() - began)
        if look is None:
            self._missed += 1
            return Outcome.UNSEEN if self._missed >= MOST_LOOKS_MISSED else None

        self._missed, self._last = 0, look

        return None

    def _observe(self) -> Outcome | None:
        """Look again and follow what moves; why the steering has to end, when it has to."""
        before = self._last
        halted = self._look()
        if halted is not None or self._last is before:
            return halted

        self._covered = self._ground.covers(self._last.colors)
        fresh = self._covered & differs(self._last.colors, before.colors)
        for track in tuple(self.tracks):
            way = track.follow(self._last.at, fresh)
            if way is not None and self.helm.turned(track, way):
                self.has_answered = True
                self.tracks.remove(track)                # the one that answers to the keys goes first
                self.tracks.insert(0, track)
        self.tracks = [track for track in self.tracks if not track.has_stopped(self._last.at)] or self.tracks[:1]
        if not self.has_answered:
            self._seek()
        if self.helm.unanswered >= max(MOST_KEYS_UNANSWERED, FEWEST_KEYS_UNANSWERED * len(self.tracks)):
            return Outcome.DEAF

        return Outcome.STILL if self.tracks[0].has_stopped(self._last.at) else None

    def _steer(self, goal: Goal | None) -> bool:
        """Send the next key when it is due; whether there is a way to the goal."""
        now, unanswered = self.senses.clock(), self.helm.unanswered
        if self.helm.waits(now):
            return True
        if self.helm.unanswered > unanswered and not self.has_answered:
            self.tracks.append(self.tracks.pop(0))       # another one may be the one that answers

        track, walls = self.tracks[0], self._walls(goal)
        is_open, turn = self.helm.turn_to(goal, track, walls, now) if goal is not None else (False, None)
        if not is_open:
            turn = self.helm.turn_to_live(track, walls, now)
        if turn is not None:
            self._send_when_due(turn, track)

        return is_open

    def _send_when_due(self, turn: Turn, track: Track) -> None:
        clock, halted = self.senses.clock, self.senses.halted
        due = track.moment_at(turn.place) - self.helm.lag
        if due > clock() + max(LONGEST_AHEAD_IN_SECONDS, self.helm.seconds_a_look):
            return
        while halted() is None and (left := due - clock()) > 0:
            self.senses.rest(min(left, PAUSE_BETWEEN_LOOKS_IN_SECONDS))
        is_too_late = clock() - due > LATEST_KEY_IN_WIDTHS * track.width / track.speed + PLANNING_IN_SECONDS
        if not is_too_late and halted() is None and self.senses.press(WAYS[turn.way]):
            self.helm.sent(turn.way, clock(), track)

    def _walls(self, goal: Goal | None) -> Walls:
        """What stands in the way: all that is not ground, but for the goal and the head of the mover."""
        track, blocked = self.tracks[0], self._covered.copy()
        cut(blocked, around(track.middle, track.width / 2 + 1, track.width / 2 + 1))[:] = False
        if goal is not None:
            cut(blocked, around(goal.place, goal.half_size[0] + 1, goal.half_size[1] + 1))[:] = False
        left, top, right, bottom = (round(side) for side in self.senses.bounds)
        blocked[:top], blocked[bottom:], blocked[:, :left], blocked[:, right:] = True, True, True, True

        return Walls(blocked)

    def _arrival(self, goal: Goal, over_since: float | None) -> Outcome | None:
        if not goal.is_drawn:
            return Outcome.REACHED if self._is_over(goal) else None
        if has_changed(goal, self._last):
            return Outcome.REACHED if self._is_near(goal) else Outcome.GONE

        is_past = over_since is not None and self.senses.clock() - over_since > LONGEST_OVER_IN_SECONDS

        return Outcome.REACHED if is_past else None

    def _is_over(self, goal: Goal) -> bool:
        """Whether the front is at the middle of a goal, or got past it since the last look."""
        track = self.tracks[0]
        (x, y), (right, down) = track.middle, track.way
        ahead = abs((x - goal.place[0]) * right + (y - goal.place[1]) * down)
        aside = abs((x - goal.place[0]) * down + (y - goal.place[1]) * right)

        return (aside <= (OVER_IN_WIDTHS if goal.is_drawn else 0.5) * track.width
                and ahead <= track.width / 2 + track.speed * self.helm.seconds_a_look / 2)

    def _is_near(self, goal: Goal) -> bool:
        track = self.tracks[0]
        slack = NEAR_IN_WIDTHS * track.width + SLACK_IN_LOOKS * track.speed * self.helm.seconds_a_look
        return self._is_within(goal, slack + max(goal.half_size))

    def _is_within(self, goal: Goal, distance: float) -> bool:
        (x, y), (at_x, at_y) = self.tracks[0].middle, goal.place

        return max(abs(x - at_x), abs(y - at_y)) <= distance

