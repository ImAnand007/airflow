from __future__ import annotations

from dataclasses import dataclass, field

from .field import Walls
from .limits import (FIRST_LAG_IN_SECONDS, LONGEST_ANSWER_IN_SECONDS, LONGEST_LAG_IN_SECONDS, SECONDS_A_LOOK,
                     SHARE_OF_A_NEW_LAG)
from .route import Body, free_ahead, route_to
from .schema import Goal, Point, Turn, Way
from .track import Track

PLANNING_IN_SECONDS = 0.01
LOOKS_BEFORE_A_TURN = 1.5            # to see the turn before, and to plan the next one
SHARE_OF_A_NEW_LOOK = 0.2
ROOM_IN_RUNS = 3.0                   # as much as this ahead, and a body with nowhere to go goes on
ENOUGH_ROOM_IN_WIDTHS = 25.0


@dataclass(frozen=True)
class _Sent:
    way: Way
    at: float
    until: float


@dataclass
class Helm:
    """Decides the next key of a mover, and learns how long one takes to turn it."""

    lag: float = FIRST_LAG_IN_SECONDS
    seconds_a_look: float = SECONDS_A_LOOK
    unanswered: int = field(default=0, init=False)       # keys in a row that turned nothing
    _turns: int = field(default=0, init=False)
    _sent: _Sent | None = field(default=None, init=False)

    def begin(self) -> None:
        """Start a leg with nothing held against the keys of the one before."""
        self.unanswered = 0

    def looked(self, seconds: float) -> None:
        """Learn how long a look takes here."""
        self.seconds_a_look += SHARE_OF_A_NEW_LOOK * (seconds - self.seconds_a_look)

    def sent(self, way: Way, at: float, track: Track) -> None:
        """Note a key, whose turn has to be seen before the next one."""
        self._sent = _Sent(way, at, at + self.lag + LONGEST_ANSWER_IN_SECONDS + 2 * track.longest_rest)

    def turned(self, track: Track, way: Way) -> bool:
        """Take in a turn of a mover; whether it is the answer to the last key."""
        if self._sent is None or self._sent.way != way or track.turned_at is None:
            return False

        lag = min(max(0.0, track.moment_of(track.turned_at) - self._sent.at), LONGEST_LAG_IN_SECONDS)
        self._turns += 1
        self.lag += max(SHARE_OF_A_NEW_LAG, 1 / self._turns) * (lag - self.lag)
        self._sent, self.unanswered = None, 0

        return True

    def waits(self, now: float) -> bool:
        """Whether the turn of the last key may still come."""
        if self._sent is None:
            return False
        if now < self._sent.until:
            return True

        self._sent = None
        self.unanswered += 1

        return False

    def body(self, track: Track) -> Body:
        """The size of a mover, and how far it goes until it can be turned again."""
        run = track.speed * (self.lag + LOOKS_BEFORE_A_TURN * self.seconds_a_look) + track.width

        return Body(track.width, least_run=run, exit_run=run + track.width)

    def next_place(self, track: Track, now: float) -> Point:
        """The first place where a key sent now can turn it."""
        return track.place_at(now + self.lag + PLANNING_IN_SECONDS)

    def turn_to(self, goal: Goal, track: Track, walls: Walls, now: float) -> tuple[bool, Turn | None]:
        """Whether there is a way to a goal, and the first turn of it."""
        route = route_to(goal, (self.next_place(track, now), track.way), walls, self.body(track))
        if route is None:
            return False, None

        return True, route.turns[0] if route.turns else None

    def turn_to_live(self, track: Track, walls: Walls, now: float) -> Turn | None:
        """The turn that keeps it off what is ahead, None while there is room."""
        place, body = self.next_place(track, now), self.body(track)
        ahead = free_ahead(place, track.way, walls, body)
        if ahead >= ROOM_IN_RUNS * body.least_run:
            return None

        (right, down), step = track.way, max(1.0, track.width)
        places = [(place[0] + right * step * number, place[1] + down * step * number)
                  for number in range(int(ahead / step) + 1)]
        enough = ENOUGH_ROOM_IN_WIDTHS * track.width
        turns = [Turn(where, way) for where in places for way in ((down, right), (-down, -right))]

        return max(turns, key=lambda turn: min(enough, free_ahead(turn.place, turn.way, walls, body)))
