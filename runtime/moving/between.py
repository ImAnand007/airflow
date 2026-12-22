from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..perception.capture import Source, start_watch
from .limits import BETWEEN_TURNS_PACE_IN_SECONDS, LONGEST_BETWEEN_TURNS_IN_SECONDS

if TYPE_CHECKING:
    from ..perception.watch import Watch
    from ..picturescreen import PictureScreen


class BetweenTurns:
    def __init__(self, clock: Callable[[], float], stopped: Callable[[], bool]) -> None:
        """Go on looking at a window that moves by itself from the end of a reply to the picture of the next turn.

        What moves is measured in the last views before a picture, and the watch of a turn ends with its reply.
        """
        self._clock, self._stopped = clock, stopped
        self._last: tuple[PictureScreen, Source] | None = None
        self._watch: Watch | None = None

    def watched(self, screen: PictureScreen, source: Source) -> None:
        """Remember what the watch of a turn looks at, and close what went on before it."""
        self.close()
        self._last = screen, source

    def begin(self) -> None:
        """Look again at what the last turn looked at, for a short time."""
        from ..perception.watch import Pacing

        self.close()
        if self._last is None:
            return

        (screen, source), until = self._last, self._clock() + LONGEST_BETWEEN_TURNS_IN_SECONDS
        self._watch = start_watch(screen, source, lambda: self._stopped() or self._clock() >= until,
                                  pacing=Pacing(BETWEEN_TURNS_PACE_IN_SECONDS))

    def close(self) -> None:
        """Stop looking."""
        watch, self._watch = self._watch, None
        if watch is not None:
            watch.close()
