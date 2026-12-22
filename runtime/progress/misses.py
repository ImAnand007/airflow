from __future__ import annotations

from collections.abc import Mapping, Sequence

from ..longtask import MAX_REPEATS
from ..result import STALE

MOST_DROPPED = 30


class Misses:
    def __init__(self) -> None:
        self._line, self._count, self._dropped = "", 0, 0

    def add(self, line: str) -> int:
        """Count a line that failed or went stale, and return how many times in a row the same one did."""
        self._count = self._count + 1 if line == self._line else 1
        self._line = line

        return self._count

    def may_go_on(self, line: str, watched: Sequence[Mapping[str, object]]) -> bool:
        """Count a line that failed or went stale, and say whether the task may still go on.

        Args:
            line: The line that did not run.
            watched: What the task did, while it is on watch: a screen that moves on its own may drop a line more often.
        """
        if not watched or watched[-1].get("status") != STALE:
            return self.add(line) < MAX_REPEATS

        self._dropped += 1

        return self._dropped < MOST_DROPPED

    def clear(self, line: str) -> None:
        """Start over once the line that was missing ran."""
        self._dropped = 0
        if line == self._line:
            self._line, self._count = "", 0
