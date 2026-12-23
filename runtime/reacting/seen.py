from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import dist, hypot

from ..moving.blobs import Blob
from ..steering.schema import Point
from .likeness import size_of
from .limits import LEAST_SPEED_IN_PIXELS, SAME_PLACE_IN_PIXELS, SAME_PLACE_IN_SIZES, SHOTS_KEPT, SPEEDS_KEPT


@dataclass(frozen=True)
class Shot:
    at: float
    place: Point


@dataclass(eq=False)
class Seen:
    """One thing from look to look, and whether it was clicked."""

    blob: Blob
    since: float
    came: float | None = None                # between the look before and that one; None for one of the first look
    click: Shot | None = None
    is_settled: bool = False                 # what came of its click was told
    followers: int = 0                       # that came where the one before had just gone
    shots: deque[Shot] = field(default_factory=lambda: deque(maxlen=SHOTS_KEPT), init=False)

    def __post_init__(self) -> None:
        self.shots.append(Shot(self.since, self.blob.center))

    @property
    def size(self) -> float:
        """Its longer side."""
        return max(size_of(self.blob))

    @property
    def speed(self) -> Point | None:
        """In pixels a second along both axes, None while it was seen once."""
        first, last = self.shots[0], self.shots[-1]
        seconds = last.at - first.at
        if seconds <= 0:
            return None

        speed = (last.place[0] - first.place[0]) / seconds, (last.place[1] - first.place[1]) / seconds

        return speed if hypot(*speed) >= LEAST_SPEED_IN_PIXELS else (0.0, 0.0)

    @property
    def is_awaited(self) -> bool:
        """Whether it was clicked and nobody knows yet what came of it."""
        return self.click is not None and not self.is_settled

    def place_at(self, at: float) -> Point:
        """Where it is at a time, as it goes now."""
        last, (across, down) = self.shots[-1], self.speed or (0.0, 0.0)

        return last.place[0] + across * (at - last.at), last.place[1] + down * (at - last.at)

    def has_at(self, shot: Shot) -> bool:
        """Whether it was at the place of a shot at its time."""
        (x, y), (width, height) = self.place_at(shot.at), size_of(self.blob)

        return abs(shot.place[0] - x) <= width / 2 and abs(shot.place[1] - y) <= height / 2

    def distance_to(self, blob: Blob, at: float) -> float:
        """How far something is from where this one should be, or from where it was last seen, as it may turn round."""
        return min(dist(blob.center, self.place_at(at)), dist(blob.center, self.shots[-1].place))

    def reach(self, may_move: bool) -> float:
        """How far from where it should be something may be drawn and still be this one."""
        rests = self.click is not None and not may_move

        return max(SAME_PLACE_IN_PIXELS, self.size * SAME_PLACE_IN_SIZES) if rests else self.size

    def goes_on(self, blob: Blob, at: float) -> None:
        """Take in the next look at it."""
        self.blob = blob
        self.shots.append(Shot(at, blob.center))


@dataclass
class InSight:
    things: list[Seen] = field(default_factory=list, init=False)
    _last_look: float | None = field(default=None, init=False)
    _speeds: deque[float] = field(default_factory=lambda: deque(maxlen=SPEEDS_KEPT), init=False)

    @property
    def fastest(self) -> float | None:
        """How fast such things went lately, in pixels a second; None while none was seen twice."""
        return max(self._speeds, default=None)

    def take(self, blobs: list[Blob], at: float) -> list[Seen]:
        """Tell the things of a look from the ones that were there before; the ones that are no longer there."""
        left, seen = list(blobs), []
        for thing in sorted(self.things, key=lambda each: each.click is None):
            nearest = min(left, key=lambda blob: thing.distance_to(blob, at), default=None)
            if nearest is None or thing.distance_to(nearest, at) > thing.reach(bool(self.fastest)):
                continue
            left.remove(nearest)
            thing.goes_on(nearest, at)
            seen.append(thing)
            self._speeds.append(hypot(*(thing.speed or (0.0, 0.0))))

        gone = [thing for thing in self.things if thing not in seen]
        came = (self._last_look + at) / 2 if self._last_look is not None else None
        self.things, self._last_look = [*seen, *(Seen(blob, at, came) for blob in left)], at

        return gone
