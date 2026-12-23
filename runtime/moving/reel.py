from __future__ import annotations

import threading
from bisect import insort
from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING

from ..perception.schema import Region, View
from .limits import LONGEST_REEL_IN_SECONDS

if TYPE_CHECKING:
    from numpy import ndarray

    from .schema import Mover


@dataclass(frozen=True)
class Shot:
    at: float
    frame: Region
    levels: ndarray      # one gray level for each point of the small view, row by row


class Reel:
    def __init__(self) -> None:
        """Keep the last small views of one window, across the turns of a request."""
        self._lock = threading.Lock()
        self._shots: list[Shot] = []

    def clear(self) -> None:
        """Forget them: they are of another window."""
        with self._lock:
            self._shots.clear()

    def keep(self, view: View) -> None:
        """Keep a view in the order of its moment; one of another size starts over."""
        import numpy

        width, height = view.thumbnail.size
        levels = numpy.frombuffer(view.thumbnail.pixels, numpy.uint8).reshape(height, width)
        shot = Shot(view.thumbnail.captured_at, view.frame, levels)
        with self._lock:
            last = self._shots[-1] if self._shots else shot
            if (last.frame, last.levels.shape) != (shot.frame, levels.shape):
                self._shots.clear()

            insort(self._shots, shot, key=attrgetter("at"))
            oldest = self._shots[-1].at - LONGEST_REEL_IN_SECONDS
            self._shots = [each for each in self._shots if each.at >= oldest]

    def movers(self) -> tuple[Mover, ...]:
        """What moves steadily in the views of the last moments."""
        from .measure import movers_in

        return movers_in(self.shots())

    def shots(self) -> list[Shot]:
        """The views of the last moments, oldest first."""
        with self._lock:
            return list(self._shots)
