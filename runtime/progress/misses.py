from __future__ import annotations


class Misses:
    def __init__(self) -> None:
        self._line, self._count = "", 0

    def add(self, line: str) -> int:
        """Count a line that failed or went stale, and return how many times in a row the same one did."""
        self._count = self._count + 1 if line == self._line else 1
        self._line = line

        return self._count

    def clear(self, line: str) -> None:
        """Start over once the line that was missing ran."""
        if line == self._line:
            self._line, self._count = "", 0
