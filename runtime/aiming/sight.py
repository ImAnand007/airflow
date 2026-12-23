from __future__ import annotations

from dataclasses import dataclass
from math import pi

import numpy

from ..steering.field import Box, around, cut, differs
from ..steering.schema import Look, Point
from .discs import Disc

INSIDE = 0.6                         # of the radius: the outline stays when another one takes its place
LEAST_CHANGED_INSIDE = 0.5
STEPS_AHEAD = (3.0, 4.5, 6.0, 7.5, 9.0, 10.5)     # radii from the middle, where it may be a moment after it went
BESIDE_IN_RADII = 2.6                # what is drawn anew there too is wider than what went
LEAST_CHANGED_AHEAD = 0.45           # of its size
MOST_CHANGED_BESIDE = 0.2


@dataclass(frozen=True, eq=False)
class Sight:
    """What is held as it was seen at rest, before a key was sent that may let it go."""

    before: Look
    held: Disc
    way: Point                       # one step to where it points

    def has_gone_in(self, look: Look) -> bool:
        """Whether something else is held by now, or what was held is on its way."""
        return self._changed(look, self.held.middle, INSIDE) >= LEAST_CHANGED_INSIDE or self._is_on_its_way(look)

    def _is_on_its_way(self, look: Look) -> bool:
        (x, y), (across, down), radius = self.held.middle, self.way, self.held.radius
        for radii in STEPS_AHEAD:
            ahead = x + across * radii * radius, y + down * radii * radius
            beside = [(ahead[0] + side * down * BESIDE_IN_RADII * radius, ahead[1] - side * across * BESIDE_IN_RADII * radius)
                      for side in (1, -1)]
            is_alone = max(self._changed(look, place, INSIDE) for place in beside) <= MOST_CHANGED_BESIDE
            if is_alone and self._changed(look, ahead, INSIDE) >= LEAST_CHANGED_AHEAD:
                return True

        return False

    def _changed(self, look: Look, place: Point, share_of_radius: float) -> float:
        """How much is drawn anew in a circle around a place."""
        reach = self.held.radius * share_of_radius
        box: Box = around(place, reach, reach)
        was, shows = cut(self.before.colors, box), cut(look.colors, box)
        if not was.size:
            return 0.0

        return min(1.0, float(numpy.asarray(differs(was, shows)).mean()) * 4 / pi)
