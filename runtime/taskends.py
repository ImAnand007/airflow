from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .actions import Action
from .chain import STALE_CHAIN
from .executor import DONE, STALE

if TYPE_CHECKING:
    from .replanwait import RoundState
    from .session_types import Report

DEFAULT_IDLE_ROUNDS = 3
IDLE = "no action in {n} rounds"
NEVER_DROPPED = frozenset(("wait", "read", "answer", "done"))
NO_ACTION = "the planner gave no action"
NO_ACTION_REPLY = "reply   -> no action line: reply only with action lines, one per line, no prose"


def idle_rounds_limit() -> int:
    """How many rounds in a row may run no action before the request ends (data/fast.yaml)."""
    from .fast import config
    return int(config().get("idle_rounds") or DEFAULT_IDLE_ROUNDS)


def exempt(action: Action) -> bool:
    """Whether a queued line of the same reply is never dropped by the destination check."""
    return action.verb in NEVER_DROPPED


def drop_chain(history: list[str], queued: Action, can_ask_again: bool) -> tuple[bool, bool]:
    """Keep a queued line that the destination check held back, and tell the planner.

    Args:
        history: The lines the planner is shown.
        queued: The line that would have run next.
        can_ask_again: Whether the planner can be given another round.

    Returns:
        Whether the request stops, and whether a new plan is asked for.
    """
    if not can_ask_again:
        return True, False

    history.append(f"{queued.line()}   -> {STALE}: {STALE_CHAIN}")

    return False, True


@dataclass(frozen=True)
class Ending:
    report: Report
    history: list[str]
    round_wait: RoundState
    is_cloud: bool
    had_a_line: bool
    ran_an_action: bool


class TaskEnds:
    def __init__(self) -> None:
        """Count the rounds that should not happen again: silent replies and rounds with no action."""
        self.silent_replies = 0
        self.idle_rounds = 0

    def round_ended(self, ending: Ending) -> bool:
        """Whether the next round asks the planner again, or the request ends here."""
        if _is_over(ending.report):
            return False

        self.idle_rounds = self.idle_rounds + 1 if _is_idle(ending) else 0
        if self.idle_rounds >= idle_rounds_limit():
            ending.report.error = IDLE.format(n=self.idle_rounds)
            return False

        return self._reply_goes_on(ending)

    def _reply_goes_on(self, ending: Ending) -> bool:
        if not ending.is_cloud:
            return False

        if ending.had_a_line:
            self.silent_replies = 0
            return _last_line_ran(ending.report)

        self.silent_replies += 1
        if self.silent_replies > 1:
            ending.report.error = NO_ACTION
            return False

        ending.history.append(NO_ACTION_REPLY)

        return True


def _is_over(report: Report) -> bool:
    return bool(report.finished or report.stopped or report.refused or report.error)


def _last_line_ran(report: Report) -> bool:
    """Whether the round ended on a line that ran, not on one held back or failed."""
    if not report.actions:
        return True

    return report.actions[-1].get("status") == DONE


def _is_idle(ending: Ending) -> bool:
    if ending.ran_an_action or ending.round_wait.idle_wait:
        return False

    return ending.round_wait.read_only_replan or not ending.had_a_line
