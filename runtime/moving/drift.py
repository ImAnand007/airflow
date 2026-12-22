from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..perception.motion import MEANINGFUL_CHANGE_LEVELS
from ..perception.schema import View
from .limits import (LEAST_AREA_IN_POINTS, LEAST_STEPS, LEAST_TRAVEL_IN_POINTS, RECENT_IN_SECONDS, SHARE_OF_STEPS)

if TYPE_CHECKING:
    from PIL import Image

MOST_STEPS = 60


@dataclass(frozen=True)
class _Seen:
    view: View
    image: Image.Image


class Drift:
    def __init__(self) -> None:
        """Compare the views of a window while nothing is done in it."""
        self._lock = threading.Lock()
        self._steps: deque[tuple[float, bool]] = deque(maxlen=MOST_STEPS)
        self._last: _Seen | None = None
        self._drawn: Image.Image | None = None
        self._is_in_doubt = False

    def begin(self, view: View | None) -> None:
        """Forget what was seen before, and compare from this view on."""
        with self._lock:
            self._start(view)

    def saw(self, view: View) -> None:
        """Compare a view with the one before it."""
        from PIL import ImageChops

        with self._lock:
            last = self._last
            if last is None or (view.frame, view.thumbnail.size) != (last.view.frame, last.view.thumbnail.size):
                self._start(view)
                return

            seen = _Seen(view, _image(view))
            step = ImageChops.difference(seen.image, last.image).point(_as_mask)
            self._steps.append((view.thumbnail.captured_at, step.getbbox() is not None))
            self._drawn = step if self._drawn is None else ImageChops.lighter(self._drawn, step)
            self._last = seen

    def moves(self) -> bool | None:
        """Whether the window moves by itself, and goes on doing it; None when too little was seen to tell."""
        with self._lock:
            if len(self._steps) < LEAST_STEPS or self._last is None or self._drawn is None:
                return None

            return self._is_restless() and _goes_far(self._drawn, self._last.view)

    def moves_after_a_turn(self, was_moving: bool) -> bool:
        """Whether the window counts as one that moves from here on.

        A small thing may go little way in one turn, so one that moved is given a second turn; a clock, which goes on
        for ever in its place, is not given a third.
        """
        moves = self.moves()
        if moves is None:
            return was_moving

        with self._lock:
            has_a_doubt, self._is_in_doubt = self._is_in_doubt, not moves

            return moves or was_moving and not has_a_doubt and self._is_restless()

    def _is_restless(self) -> bool:
        since = self._steps[-1][0] - RECENT_IN_SECONDS
        recent = [has_moved for at, has_moved in self._steps if at >= since]

        return sum(recent) >= SHARE_OF_STEPS * len(recent)

    def _start(self, view: View | None) -> None:
        self._steps.clear()
        self._last, self._drawn = _Seen(view, _image(view)) if view is not None else None, None


def _image(view: View) -> Image.Image:
    from PIL import Image

    return Image.frombytes("L", tuple(view.thumbnail.size), view.thumbnail.pixels)


def _as_mask(level: int) -> int:
    return 255 if level >= MEANINGFUL_CHANGE_LEVELS else 0


def _goes_far(drawn: Image.Image, view: View) -> bool:
    """Whether what changed covers some ground: a caret, a clock and a spinner change in one small place."""
    bounds = drawn.getbbox()
    if bounds is None:
        return False

    across, down = view.frame[2] / drawn.width, view.frame[3] / drawn.height
    travel = max((bounds[2] - bounds[0]) * across, (bounds[3] - bounds[1]) * down)

    return (travel >= LEAST_TRAVEL_IN_POINTS
            and drawn.histogram()[255] * across * down >= LEAST_AREA_IN_POINTS)
