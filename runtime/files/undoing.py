from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from ..actiontiming import EFFECT_VERBS
from ..clipboard_shortcuts import normalized_keys

UNDO_KEY = "cmd+z"
RECENT_IN_SECONDS = 180.0
# After one of these an undo is about what the app in front did, and no longer about the files before it.
WORKS_IN_AN_APP = frozenset((
    "type", "paste", "press", "key", "drag", "open", "menu", "run", "again", "steer", "place", "aim"))
# After any of these in a later command the person is on to something else.
DOES_SOMETHING = EFFECT_VERBS - {"remember"}

Step = tuple[str, ...]        # the lines that take back one line, in their order


class FileUndo:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Keep the lines that take back what the last command did with files: no app in front knows how to."""
        self._clock = clock
        self._steps: list[Step] = []
        self._command: object = None
        self._app: str | None = None
        self._at = 0.0

    def did(self, lines: Sequence[str], command: object, app: str | None = None) -> None:
        """Keep how to undo one line, before the ones of the same command that ran earlier.

        Args:
            lines: The lines that undo it.
            command: What the person asked for; None is never the same one.
            app: The app in front.
        """
        if self._is_another(command):
            self._steps = []
        self._steps, self._command = [tuple(lines), *self._steps], command
        self._app, self._at = app, self._clock()

    def saw(self, verb: str, command: object) -> None:
        """Forget it once something was done in an app, or anything at all in a later command."""
        if verb in WORKS_IN_AN_APP or (verb in DOES_SOMETHING and self._is_another(command)):
            self._steps = []

    def take(self, app: str | None = None, *, shows_files: bool = False) -> list[Step]:
        """The steps that undo the last work, the last first; none when an undo is not about it.

        Args:
            app: The app in front now: another one than then has an undo of its own.
            shows_files: Whether it is the one that shows files, where the person looks at what was done.
        """
        steps, self._steps = self._steps, []
        is_about_files = shows_files or app == self._app

        return steps if is_about_files and self._clock() - self._at <= RECENT_IN_SECONDS else []

    def keep(self, steps: Sequence[Step]) -> None:
        """Put back the steps that could not be undone, for when what was in their way is gone."""
        self._steps = list(steps)

    def _is_another(self, command: object) -> bool:
        return command is None or command is not self._command


def is_undo(verb: str, combo: str) -> bool:
    """Whether a line asks for the last thing to be undone."""
    return verb == "key" and normalized_keys(combo) == UNDO_KEY
