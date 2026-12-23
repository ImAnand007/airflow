from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from ..clipboard_shortcuts import normalized_keys

UNDO_KEY = "cmd+z"
RECENT_IN_SECONDS = 180.0
# After one of these an undo is about what the app in front did, and no longer about the files before it.
WORKS_IN_AN_APP = frozenset((
    "type", "paste", "press", "key", "drag", "open", "menu", "run", "again", "steer", "place", "aim"))


class FileUndo:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Keep the lines that take back what the last command did with files: no app in front knows how to."""
        self._clock = clock
        self._lines: list[str] = []
        self._command: object = None
        self._at = 0.0

    def did(self, lines: Sequence[str], command: object) -> None:
        """Keep how to undo one line, before the ones of the same command that ran earlier."""
        if command is not self._command:
            self._lines = []
        self._lines, self._command, self._at = [*lines, *self._lines], command, self._clock()

    def saw(self, verb: str) -> None:
        """Forget it once something was done in an app."""
        if verb in WORKS_IN_AN_APP:
            self._lines = []

    def take(self) -> list[str]:
        """The lines that undo the last work, once and while it is recent; none otherwise."""
        lines, self._lines = self._lines, []

        return lines if self._clock() - self._at <= RECENT_IN_SECONDS else []


def is_undo(verb: str, combo: str) -> bool:
    """Whether a line asks for the last thing to be undone."""
    return verb == "key" and normalized_keys(combo) == UNDO_KEY
