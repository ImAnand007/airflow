from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import puthere
from .actions import Action
from .chain import STALE_CHAIN
from .executor import DONE, STALE
from .longtask import NOTHING_CAME

if TYPE_CHECKING:
    from .historyprivacy import PlannerHistory
    from .longtask import Budget
    from .planner import Call
    from .providers.base import Brain
    from .replanwait import RoundState
    from .revision import Revision, Ticket
    from .session_types import Report
    from .snapshot import Snapshot
    from .stopflag import StopFlag

DEFAULT_IDLE_ROUNDS = 3
IDLE = "no action in {n} rounds"
NO_ACTION = "the planner gave no action"
NO_ACTION_REPLY = "reply   -> no action line: reply only with action lines, one per line, no prose"
ASK_INTENT = "ask"
CLOSE = ("The task has ended. Reply with one answer line only: what was done and what was not, in the "
         "user's language. No other line is accepted.")
DEFAULT_UNFINISHED = "I could not finish the task."
DEFAULT_UNTOLD = "I could not say what was done."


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


@dataclass(frozen=True)
class Ending:
    report: Report
    history: list[str]
    round_wait: RoundState
    is_cloud: bool
    had_a_line: bool
    ran_an_action: bool
    origin: Snapshot | None = None


class TaskEnds:
    def __init__(self) -> None:
        """Count the rounds that should not happen again: silent replies and rounds with no action."""
        self.silent_replies = 0
        self.idle_rounds = 0
        self.asked_to_write = False

    def round_ended(self, ending: Ending) -> bool:
        """Whether the next round asks the planner again, or the request ends here."""
        if self._owes_a_write(ending):
            return True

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

        if puthere.wrote_in_the_destination(report, ending.origin):
            return False

        self.asked_to_write = True
        report.finished = False
        ending.history.append(puthere.corrective_line(ending.origin))

        return True


def _is_over(report: Report) -> bool:
    return bool(report.finished or report.stopped or report.refused or report.error)


def _last_line_ran(report: Report) -> bool:
    """Whether the round ended on a line that ran, not on one held back or failed."""
    if not report.actions:
        return True

    return report.actions[-1].get("status") == DONE


def _is_idle(ending: Ending) -> bool:
    """A round with no action on the Mac and no local wait: no directive of its own is progress."""
    return not (ending.ran_an_action or ending.round_wait.idle_wait)


@dataclass(frozen=True)
class Closing:
    brain: Brain
    report: Report
    projection: PlannerHistory
    is_private: bool
    snapshot: Snapshot | None
    budget: Budget
    stop: StopFlag
    revision: Revision | None
    ticket: Ticket | None
    account: Callable[[Report], None]


def close_report(closing: Closing, write: Callable[[Report], None]) -> None:
    """Let the planner close a task that ended without an answer, then write the report out."""
    closing_answer(closing)
    write(closing.report)


def closing_answer(closing: Closing) -> None:
    """Give the user the planner's own closing words, or the local reason when it may not ask."""
    report = closing.report
    if report.answer or report.refused:
        return
    if _needs_words(closing):
        report.answer = _reason_or_closing(closing)


def _needs_words(closing: Closing) -> bool:
    """Whether a task that ended without an answer still owes the user words.

    A task owes words when it gave up, when it finished but was asked to be told and did not
    answer, or when it simply ended without a done and without a reason of its own.
    """
    report = closing.report
    if report.error:
        return True
    if report.finished:
        return _can_ask(closing) and asks_to_be_told(report.transcript, report.lang)

    return bool(closing.brain.cloud and not report.stopped)


def _reason_or_closing(closing: Closing) -> str:
    """The planner's own closing words for a task that ended without one, or the localized reason."""
    if not _can_ask(closing) or not _may_ask(closing):
        return _local_reason(closing.report)

    return _planned_answer(closing) or _local_reason(closing.report)


def _local_reason(report: Report) -> str:
    """The localized reason for a task that ended without an answer: gave up, or did not tell."""
    return untold_reason(report.lang) if report.finished else unfinished_reason(report.lang)


def _can_ask(closing: Closing) -> bool:
    """Whether the task is one the closing request is allowed on: a live cloud task of its own."""
    return bool(closing.brain.cloud and (closing.budget.long or closing.budget.automatic))


def asks_to_be_told(transcript: str, lang: str) -> bool:
    """Whether the request asks for something to be said back (data/lang/<code>.yaml: fast.verbs.ask)."""
    from .lang import document, fold
    try:
        fast = document(lang).get("fast") or {}
        verbs = fast.get("verbs") or {}
        said = " ".join(fold(transcript).split())

        return any(_says(said, fold(str(verb))) for verb in verbs.get(ASK_INTENT) or [])
    except (KeyError, OSError, ValueError):
        return False


def _says(said: str, phrase: str) -> bool:
    """Whether the folded request contains the folded phrase as whole words."""
    phrase = phrase.strip()
    if not phrase:
        return False

    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", said) is not None


def _may_ask(closing: Closing) -> bool:
    """Whether the closing request is allowed: a live task, current words, inside its own limits.

    The closing request is one call after the last round, not a planning round, so the round
    budget never bounds it; its named time and cost limits still do.
    """
    if closing.stop.is_set() or _is_superseded(closing):
        return False

    return not closing.budget.is_spent(closing.report.ms_total / 1000, closing.report.cost_usd)


def _is_superseded(closing: Closing) -> bool:
    if closing.revision is None or closing.ticket is None:
        return False

    return not closing.revision.is_current(closing.ticket)


def _planned_answer(closing: Closing) -> str:
    """One answer line the planner writes to close the task, or "" when it gives none or fails."""
    from .planner import BrainError
    report = closing.report
    before = closing.brain.last
    try:
        lines = closing.brain.plan(report.lang, f"{report.transcript.rstrip()} {CLOSE}", closing.snapshot,
                                   _shown(closing), **_notes_of(closing.brain))
        answers = [action.text.strip() for action in lines if action.verb == "answer" and action.text]
    except (BrainError, OSError, RuntimeError, ValueError):
        return ""
    finally:
        _count_call(closing, before)

    return " ".join(answers)


def _shown(closing: Closing) -> list[str]:
    """The history as the last planning turn saw it: the same projection and the same privacy mode."""
    windowed = closing.budget.long or closing.budget.automatic

    return closing.projection.view(private=closing.is_private, windowed=windowed)


def _notes_of(brain: Brain) -> dict[str, list]:
    return {"notes": []} if "notes" in inspect.signature(brain.plan).parameters else {}


def _count_call(closing: Closing, before: Call | None) -> None:
    """Record the closing call's cost, turn and time like any other planner call."""
    call = closing.brain.last
    if call is None or call is before:
        return

    closing.account(closing.report)
    closing.budget.planner_turn += 1
    closing.report.ms_total = round(closing.report.ms_total + (call.ms_total or 0.0), 1)


def unfinished_reason(lang: str) -> str:
    """The localized reason a task could not be finished, from the language pack."""
    return _answer_phrase(lang, "unfinished", DEFAULT_UNFINISHED)


def untold_reason(lang: str) -> str:
    """The localized reason a finished task could not say what it did, from the language pack."""
    return _answer_phrase(lang, "untold", DEFAULT_UNTOLD)


def _answer_phrase(lang: str, key: str, fallback: str) -> str:
    from .lang import document
    try:
        answers = document(lang).get("answers") or {}
    except (KeyError, OSError, ValueError):
        return fallback

    return str(answers.get(key) or fallback)


def nothing_came(lang: str) -> str:
    """The localized reason a task ended because a wait brought no change."""
    return _answer_phrase(lang, "nothing_changed", NOTHING_CAME)
