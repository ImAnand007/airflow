from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy

from .limits import RESTS_OF_A_STOP, SHORTEST_STOP_IN_SECONDS
from .schema import Point, Way, across, along, moved

MOST_SAMPLES = 60
SAMPLED_IN_SECONDS = 2.0
LEAST_SAMPLED_IN_SECONDS = 0.5       # to read a new speed from the places
LEAST_SAMPLES = 8
LEAST_PIXELS = 2                     # that are new, for a step
LEAST_SHARE_TO_THE_SIDE = 0.35       # of its width: less is its head, which may be a little wider
MOST_STEP_IN_WIDTHS = 2.5
LEAST_SPEED = 1.0                    # in pixels a second: what was measured as still may have just rested


@dataclass
class Track:
    middle: Point                    # of its head: half its width behind its front
    way: Way
    width: float
    speed: float                     # in pixels a second
    at: float
    gone: float = field(default=0.0, init=False)             # how far its head went since it was found
    turned_at: float | None = field(default=None, init=False)     # `gone` at its last turn
    longest_rest: float = field(default=0.0, init=False)
    _stepped_at: float = field(default=0.0, init=False)
    _samples: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=MOST_SAMPLES), init=False)
    _offset: float = field(default=0.0, init=False)
    _is_seen: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self._stepped_at, self.speed = self.at, max(LEAST_SPEED, self.speed)
        self._offset = -self.speed * self.at

    @property
    def front(self) -> Point:
        """The middle of its front edge."""
        return moved(self.middle, self.way, self.width / 2)

    def gone_at(self, moment: float) -> float:
        """How far it will have gone at a moment."""
        return self._offset + self.speed * moment

    def moment_of(self, gone: float) -> float:
        """When it will have gone so far."""
        return (gone - self._offset) / self.speed

    def place_at(self, moment: float) -> Point:
        """Where the middle of its head is at a moment, if it goes on as it does."""
        return moved(self.middle, self.way, max(0.0, self.gone_at(moment) - self.gone))

    def moment_at(self, place: Point) -> float:
        """When it gets level with a place that is ahead."""
        return self.moment_of(self.gone + along(place, self.way) - along(self.middle, self.way))

    def has_stopped(self, now: float) -> bool:
        """Whether nothing new came at its front for longer than it ever rested."""
        return now - self._stepped_at > max(SHORTEST_STOP_IN_SECONDS, RESTS_OF_A_STOP * self.longest_rest)

    def follow(self, at: float, fresh: numpy.ndarray) -> Way | None:
        """Take in where something new is drawn; gives the way it turned to, when it did.

        Args:
            at: When the look was taken.
            fresh: Where something that is not the ground was drawn since the look before.
        """
        turned = self._step(at, fresh)
        self.at = at
        self._samples.append((at, self.gone))
        self._fit()

        return turned

    def _step(self, at: float, fresh: numpy.ndarray) -> Way | None:
        reach = MOST_STEP_IN_WIDTHS * self.width + 1.5 * self.speed * max(0.0, at - self.at)
        places = _places(fresh, self.middle, reach)
        if len(places) < LEAST_PIXELS:
            return None

        ahead = places @ numpy.array(self.way) - along(self.middle, self.way)
        aside = places @ numpy.array((abs(self.way[1]), abs(self.way[0]))) - across(self.middle, self.way)
        half = self.width / 2
        turned = self._turn(ahead, aside, half)
        if turned is None:
            on_line = ahead[numpy.abs(aside) <= half + 1]
            step = float(on_line.max()) + 0.5 - half if len(on_line) else 0.0
            if step <= 0:
                return None
            self._go(at, step)

            return None

        place, way, distance = turned
        self._go(at, place)
        self.turned_at, self.way = self.gone, way
        self._go(at, distance)

        return way

    def _turn(self, ahead: numpy.ndarray, aside: numpy.ndarray, half: float) -> tuple[float, Way, float] | None:
        """How far ahead it turned, to which way, and how far it went since; None when it did not."""
        for side in (1, -1):
            is_there = (aside * side > half + 0.5) & (ahead >= -half - 1)
            if is_there.sum() < LEAST_PIXELS:
                continue

            reached = float((aside[is_there] * side).max()) + 0.5 - half
            begins = float((aside[is_there] * side).min()) - half
            if reached < LEAST_SHARE_TO_THE_SIDE * self.width or begins > self.width:
                continue

            level = float(ahead[is_there].min() + ahead[is_there].max()) / 2
            way = (side * abs(self.way[1]), side * abs(self.way[0]))

            return level, way, reached

        return None

    def _go(self, at: float, distance: float) -> None:
        self.middle = moved(self.middle, self.way, distance)
        self.gone += distance
        if self._is_seen:
            self.longest_rest = max(self.longest_rest, min(at - self._stepped_at, SHORTEST_STOP_IN_SECONDS))
        else:
            self._samples.clear()            # where it was measured is not as exact as where it is seen
        self._stepped_at, self._is_seen = at, True

    def _fit(self) -> None:
        moments, gone = numpy.array([each for each in self._samples if each[0] >= self.at - SAMPLED_IN_SECONDS]).T
        middle, center = moments.mean(), gone.mean()
        if len(moments) >= LEAST_SAMPLES and moments[-1] - moments[0] >= LEAST_SAMPLED_IN_SECONDS:
            spread = float(((moments - middle) ** 2).sum())
            self.speed = max(LEAST_SPEED, float(((moments - middle) * (gone - center)).sum()) / spread)
        self._offset = float(center - self.speed * middle)


def _places(fresh: numpy.ndarray, middle: Point, reach: float) -> numpy.ndarray:
    """The middles of the pixels that are set around a point."""
    left, top = max(0, int(middle[0] - reach)), max(0, int(middle[1] - reach))
    rows, columns = numpy.nonzero(fresh[top:int(middle[1] + reach) + 1, left:int(middle[0] + reach) + 1])

    return numpy.stack((columns + left + 0.5, rows + top + 0.5), axis=1)
