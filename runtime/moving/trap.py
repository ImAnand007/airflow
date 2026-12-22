from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .change import Change
from .enums import Ending
from .limits import LONGEST_RESTLESS_IN_SECONDS, MOST_LOOKS_MISSED, PAUSE_BETWEEN_LOOKS_IN_SECONDS

if TYPE_CHECKING:
    from numpy import ndarray

    from .pace import Pace


@dataclass
class Trap:
    look: Callable[[], ndarray | None]       # one look at the place
    is_same_window: Callable[[], bool]       # as the watch of the turn last saw it: it takes no time to ask
    change: Change
    pace: Pace
    ending: Ending | None = None             # given when what went before already says how the wait ends
    looks: int = field(default=0, init=False)
    _looking_seconds: float = field(default=0.0, init=False)
    _missed: int = field(default=0, init=False)

    def arm(self) -> None:
        """See how the place is now: two looks, as one alone may catch something that goes by."""
        for _ in range(2):
            self.ending = self.ending or self._see()

    def spring(self, longest_in_seconds: float) -> Ending:
        """Wait until what is drawn at the place changes, for at most so long."""
        clock = self.pace.clock
        began = clock()
        while self.ending is None and not self.pace.stopped():
            self.pace.reader.pump(PAUSE_BETWEEN_LOOKS_IN_SECONDS)
            waited = clock() - began
            if waited >= longest_in_seconds:
                return Ending.NEVER
            if waited >= LONGEST_RESTLESS_IN_SECONDS and self.change.is_restless:
                return Ending.RESTLESS
            self.ending = self._see()

        return Ending.STOPPED if self.pace.stopped() else self.ending

    @property
    def seconds_a_look(self) -> float | None:
        """How long one look takes here, None before the first one."""
        return self._looking_seconds / self.looks if self.looks else None

    def _see(self) -> Ending | None:
        if not self.is_same_window():
            return Ending.LOST

        began = self.pace.clock()
        seen = self.look()
        self._looking_seconds += self.pace.clock() - began
        self.looks += 1
        if seen is None:
            self._missed += 1
            return Ending.UNSEEN if self._missed >= MOST_LOOKS_MISSED else None

        self._missed = 0

        return Ending.CAME if self.change.came(seen) else None
