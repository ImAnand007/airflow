from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .longtask import NOTHING_CAME

if TYPE_CHECKING:
    from .historyprivacy import PlannerHistory
    from .longtask import Budget
    from .planner import Call
    from .providers.base import Brain
    from .revision import Revision, Ticket
    from .session_types import Report
    from .snapshot import Snapshot
    from .stopflag import StopFlag

ASK_INTENT = "ask"
CLOSE = ("The task has ended. Reply with one answer line only: what was done and what was not, in the "
         "user's language. No other line is accepted.")
DEFAULT_UNFINISHED = "I could not finish the task."
DEFAULT_UNTOLD = "I could not say what was done."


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


def nothing_came(lang: str) -> str:
    """The localized reason a task ended because a wait brought no change."""
    return _answer_phrase(lang, "nothing_changed", NOTHING_CAME)


def _answer_phrase(lang: str, key: str, fallback: str) -> str:
    from .lang import document
    try:
        answers = document(lang).get("answers") or {}
    except (KeyError, OSError, ValueError):
        return fallback

    return str(answers.get(key) or fallback)
