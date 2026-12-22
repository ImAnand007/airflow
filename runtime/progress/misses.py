from __future__ import annotations

from ..longtask import MAX_REPEATS

MOST_DROPPED = 30


class Misses:
    def __init__(self) -> None:
        self._line, self._count, self._dropped = "", 0, 0

    def add(self, line: str) -> int:
        """Count a line that failed or went stale, and return how many times in a row the same one did."""
        self._count = self._count + 1 if line == self._line else 1
        self._line = line

        return self._count

    def may_go_on(self, line: str, *, is_dropped: bool) -> bool:
        """Count a line that failed or went stale, and say whether the task may still go on.

        Args:
            line: The line that did not run.
            is_dropped: Whether a screen that moves on its own dropped it, which may happen more often.
        """
        if not is_dropped:
            return self.add(line) < MAX_REPEATS

        self._dropped += 1

        return self._dropped < MOST_DROPPED

    def clear(self, line: str) -> None:
        """Start over once the line that was missing ran."""
        self._dropped = 0
        if line == self._line:
            self._line, self._count = "", 0
