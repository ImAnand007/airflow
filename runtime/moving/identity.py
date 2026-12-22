from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .limits import FRESH_IN_SECONDS

if TYPE_CHECKING:
    from ..perception.watch import Watch


class SameWindow:
    def __init__(self, holds: Callable[[], bool], clock: Callable[[], float]) -> None:
        """Know all the time whether the window of a turn is still the one in front, without asking at every look.

        The watch of the turn checks it with each of its views. It is asked directly when no view came for a while.
        """
        self.holds = holds
        self.watch: Watch | None = None
        self._clock, self._seen_at = clock, clock()

    def was_seen(self) -> None:
        """Note that a view of the window was just taken, which is only done while it is the one in front."""
        self._seen_at = self._clock()

    def is_still(self) -> bool:
        """Whether it was the one in front a moment ago."""
        is_watched = self.watch is not None and not self.watch.is_lost()
        if is_watched and self._clock() - self._seen_at <= FRESH_IN_SECONDS:
            return True
        if not self.holds():
            return False

        self.was_seen()

        return True
