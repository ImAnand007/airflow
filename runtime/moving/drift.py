from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import reduce
from typing import TYPE_CHECKING

from ..perception.motion import MEANINGFUL_CHANGE_LEVELS
from ..perception.schema import View
from .limits import (FIRST_LOOK_IN_SECONDS, LEAST_AREA_IN_POINTS, LEAST_STEPS, LEAST_TRAVEL_IN_POINTS,
                     RECENT_IN_SECONDS, SECOND_LOOK_IN_SECONDS, SHARE_OF_STEPS)
from .tracks import Tracks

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
        self._recent: list[tuple[float, Image.Image]] = []      # what each of the last views drew again
        self._tracks = Tracks()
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
            self._follow(step, view)
            self._drawn = step if self._drawn is None else ImageChops.lighter(self._drawn, step)
            self._last = seen

    def moves(self) -> bool | None:
        """Whether the window moves by itself, and goes on doing it; None when too little was seen to tell."""
        with self._lock:
            if len(self._steps) < LEAST_STEPS or self._last is None or self._drawn is None:
                return None

            return self._is_restless() and _goes_far(self._drawn, self._last.view) and self._gets_somewhere()

    @property
    def has_stepped(self) -> bool:
        """Whether anything at all was drawn anew since it began."""
        with self._lock:
            return any(step for _, step in self._steps)

    def is_seen(self, watch_for: Callable[[Callable[[], bool | None], float], bool]) -> bool:
        """Watch for a moment whether the window moves by itself, and longer when anything at all was drawn in it."""
        if watch_for(self.moves, FIRST_LOOK_IN_SECONDS):
            return True

        return self.has_stepped and watch_for(self.moves, SECOND_LOOK_IN_SECONDS)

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

            return moves or was_moving and not has_a_doubt and self._is_restless() and self._gets_somewhere()

    def _is_restless(self) -> bool:
        recent = [has_moved for at, has_moved in self._steps if at >= self._since()]

        return sum(recent) >= SHARE_OF_STEPS * len(recent)

    def _gets_somewhere(self) -> bool:
        """Whether what was drawn again lately goes from place to place, or covers some ground more than once.

        Two clocks of a page are as restless as something that moves, and one large redraw comes with every new page.
        """
        return self._tracks.go_somewhere(self._since()) or self._covers_ground_again()

    def _covers_ground_again(self) -> bool:
        from PIL import ImageChops

        drawn = sorted((step for _, step in self._recent), key=lambda step: step.histogram()[255])[:-1]

        return bool(drawn) and _goes_far(reduce(ImageChops.lighter, drawn), self._last.view)

    def _since(self) -> float:
        return self._steps[-1][0] - RECENT_IN_SECONDS

    def _follow(self, step: Image.Image, view: View) -> None:
        self._recent = [(at, drawn) for at, drawn in self._recent if at >= self._since()]
        bounds = step.getbbox()
        if bounds is None:
            return

        across, down = view.frame[2] / step.width, view.frame[3] / step.height
        self._recent.append((view.thumbnail.captured_at, step))
        self._tracks.add(((bounds[0] + bounds[2]) / 2 * across, (bounds[1] + bounds[3]) / 2 * down),
                         view.thumbnail.captured_at)

    def _start(self, view: View | None) -> None:
        self._steps.clear()
        self._recent, self._tracks = [], Tracks()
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
