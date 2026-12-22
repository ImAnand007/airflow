from __future__ import annotations

from dataclasses import dataclass, field
from math import dist

from .limits import LEAST_WAY_OF_A_TRACK_IN_POINTS, MOST_BETWEEN_STEPS_IN_POINTS
from .schema import Point


@dataclass
class _Track:
    began: Point
    latest: Point
    at: float


@dataclass
class Tracks:
    _tracks: list[_Track] = field(default_factory=list)

    def add(self, middle: Point, at: float) -> None:
        """Take in the middle of what one more view drew again: it goes on with the track it is close to, or begins one."""
        nearest = min(self._tracks, key=lambda track: dist(track.latest, middle), default=None)
        if nearest is None or dist(nearest.latest, middle) > MOST_BETWEEN_STEPS_IN_POINTS:
            self._tracks.append(_Track(middle, middle, at))
            return

        nearest.latest, nearest.at = middle, at

    def go_somewhere(self, since: float) -> bool:
        """Whether something that was drawn again since a moment got away from where it began: a clock never does."""
        return any(track.at >= since and dist(track.began, track.latest) >= LEAST_WAY_OF_A_TRACK_IN_POINTS
                   for track in self._tracks)
