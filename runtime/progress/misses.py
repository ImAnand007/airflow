from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from ..actions import Action
from ..actiontiming import EFFECT_VERBS, extract_verb
from ..longtask import MAX_REPEATS, is_wait
from ..result import STALE
from .repetitions import asked_repetitions

if TYPE_CHECKING:
    from ..session_types import Report

MOST_DROPPED = 30
ENOUGH_TIMES = MAX_REPEATS - 1
KEPT_BACK = (
    "   -> not sent again: it ran twice, with a wait after each, and this window stayed as it was. What it does may show "
    "in another window or app, or it does nothing here: look there, or do something else.")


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


def enough_times(request: Report) -> float:
    """How many times in a row a step may run and change nothing: twice, or as often as the person asked."""
    return max(ENOUGH_TIMES, asked_repetitions(request.transcript, request.lang))


def hold_back(action: Action, history: list[str]) -> int:
    """Keep back a step that changed nothing the last times it ran, when the planner waited after each of them.

    Args:
        action: The step about to run once more.
        history: What the planner is told of the task, where the step is written down as not sent.

    Returns:
        How many times in a row it was kept back, or 0 when it may run.
    """
    note, held, steps, has_waited = f"{action.line()}{KEPT_BACK}", 1, 0, False
    for entry in reversed(history):
        if entry == note:
            held += 1
        elif is_wait(entry):
            has_waited = True
        elif extract_verb(entry) in EFFECT_VERBS:
            if not has_waited:
                return 0
            steps, has_waited = steps + 1, False
        if steps == ENOUGH_TIMES:
            history.append(note)
            return held

    return 0
