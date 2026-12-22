from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import puthere, repeatedanswer
from .actions import Action
from .chain import STALE_CHAIN
from .executor import DONE, NOOP, STALE
from .switching import already_seen

if TYPE_CHECKING:
    from .onwatch import Watch
    from .replanwait import RoundState
    from .session_types import Report

DEFAULT_IDLE_ROUNDS = 3
STALE_REPLAN = ("The last target changed before dispatch. Nothing ran. Inspect this fresh view and "
                "choose a verified target or a different route. Stop if the destination is uncertain.")
IDLE = "no action in {n} rounds"
LEFT_OVER = "not run: the reply was longer than what runs at once. Go on from this line"
KEEP_ACTING = "No action ran in the last {n} turns. Send the next action line now, or answer what blocks it."
NO_ACTION = "the planner gave no action"
NO_ACTION_REPLY = "reply   -> no action line: reply only with action lines, one per line, no prose"


def idle_rounds_limit() -> int:
    """How many rounds in a row may run no action before the request ends (data/fast.yaml)."""
    from .fast import config
    return int(config().get("idle_rounds") or DEFAULT_IDLE_ROUNDS)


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


def tell_left_over(history: list[str], queued: Action) -> bool:
    """Tell the planner the first line of its reply that the limit of lines left out, so it goes on from there."""
    history.append(f"{queued.line()}   -> {LEFT_OVER}")

    return True


@dataclass(frozen=True)
class Ending:
    report: Report
    history: list[str]
    round_wait: RoundState
    is_cloud: bool
    had_a_line: bool
    ran_an_action: bool
    continuing: bool = False


class TaskEnds:
    def __init__(self, declare_done: Callable[[], bool] | None = None, watch: Watch | None = None) -> None:
        """Count the rounds that should not happen again: silent replies and rounds with no action.

        Args:
            declare_done: Checks the request as a done of the planner is checked; True when it is sent back.
            watch: What the planner said that the task waits for, when it did.
        """
        self.declare_done, self.watch = declare_done, watch
        self.silent_replies = 0
        self.idle_rounds = 0
        self.asked_to_write = False
        self.recovered_stale = False
        self.answers = repeatedanswer.AnswersSinceTheLastAction()

    def round_ended(self, ending: Ending) -> bool:
        """Whether the next round asks the planner again, or the request ends here."""
        self.answers.read_round(ending.history, ending.ran_an_action)
        if self._goes_on_watching(ending) or self._owes_a_write(ending):
            return True

        if _is_over(ending.report):
            return False
        if self._ended_its_watch(ending):
            return False

        self.idle_rounds = self.idle_rounds + 1 if self._is_idle(ending) else 0
        if ending.ran_an_action:
            self.recovered_stale = False
        if self._ended_with_an_answer(ending):
            return False
        if self.idle_rounds >= idle_rounds_limit():
            if ending.continuing and not self.recovered_stale and _dropped_this_round(ending.report):
                ending.history.append(STALE_REPLAN)
                self.recovered_stale = True
                self.idle_rounds = 0
                return True
            ending.report.error = IDLE.format(n=self.idle_rounds)
            return False
        if self.idle_rounds == idle_rounds_limit() - 1 and ending.is_cloud:
            ending.history.append(KEEP_ACTING.format(n=self.idle_rounds))
        if ending.is_cloud and ending.ran_an_action and (note := already_seen(ending.report.actions)):
            ending.history.append(note)

        return self._reply_goes_on(ending)

    def _goes_on_watching(self, ending: Ending) -> bool:
        """Whether the round only said that what the task waits for did not happen yet, and was reminded of the wait."""
        if self.watch is None or _is_over(ending.report):
            return False

        return self.watch.round_goes_on(ran_an_action=ending.ran_an_action, has_only_told=_has_only_told(ending))

    def _ended_its_watch(self, ending: Ending) -> bool:
        """Whether the planner answered again after the reminder, which ends the task as a done does."""
        if self.watch is None or self.declare_done is None or not self.watch.was_reminded or not _has_only_told(ending):
            return False

        self.declare_done()

        return ending.report.finished

    def _is_idle(self, ending: Ending) -> bool:
        """A round with no action on the Mac and no local wait: no directive of its own is progress.

        On watch the screen moves, so a round whose line was dropped for that reason tried to act.
        """
        if self.watch is not None and self.watch.is_on and _dropped_this_round(ending.report):
            return False

        return not (ending.ran_an_action or ending.round_wait.idle_wait)

    def _ended_with_an_answer(self, ending: Ending) -> bool:
        """Whether the round repeated an answer, or is the last one after an answer given twice.

        An answer that was sent back does not stand because the last round looks once more or says nothing.
        """
        if self.declare_done is None or not ending.is_cloud or not self.idle_rounds:
            return False

        concludes = ending.had_a_line and not ending.round_wait.read_only_replan
        is_the_last_round = self.idle_rounds >= idle_rounds_limit()
        if concludes and not (self.answers.is_repeated or is_the_last_round):
            return False
        if not concludes and (self.answers.is_sent_back or not is_the_last_round):
            return False

        return repeatedanswer.finishes(ending.report, ending.history, self.declare_done)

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

    def _owes_a_write(self, ending: Ending) -> bool:
        """Give one corrective round to a request that answered before writing where it asked.

        A request that asks to put something in a place is only done once a typing, pasting or
        saving line ran there. The planner is told once, in its own history, and then the ordinary
        rules apply: a second answer ends the request and its answer stands.
        """
        report = ending.report
        if self.asked_to_write or not ending.is_cloud:
            return False

        if report.stopped or report.refused or report.error:
            return False

        if not (report.finished or report.answer) or not puthere.asks_to_put_somewhere(report):
            return False

        if puthere.wrote_something(report):
            return False

        self.asked_to_write = True
        report.finished = False
        ending.history.append(puthere.CORRECTIVE)

        return True


def _is_over(report: Report) -> bool:
    return bool(report.finished or report.stopped or report.refused or report.error)


def _last_line_ran(report: Report) -> bool:
    """Whether the round ended on a line that ran, not on one held back or failed."""
    if not report.actions:
        return True

    return report.actions[-1].get("status") in (DONE, NOOP)


def _dropped_this_round(report: Report) -> bool:
    start = report.actions_at_fresh_replan
    return start is not None and start < len(report.actions) and report.actions[-1].get("status") == STALE


def _has_only_told(ending: Ending) -> bool:
    """Whether all that a round of the planner did was to give an answer."""
    round_wait = ending.round_wait
    has_done_more = ending.ran_an_action or round_wait.idle_wait or round_wait.read_only_replan

    return bool(ending.had_a_line and ending.report.answer) and not has_done_more
