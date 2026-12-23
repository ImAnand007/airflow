from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import quoted
from .actions import VERBS
from .actiontiming import extract_verb
from .errorlog import attempt
from .errors import OverBudget
from .longtask import NOTHING_CAME
from .progress.messages import CHANGES_SCREEN
from .session_policy import redact_line

if TYPE_CHECKING:
    from .errors import BrainError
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
MOST_PLAIN_CHARACTERS = 600
DEFAULT_UNFINISHED = "I could not finish the task."
DEFAULT_UNANSWERED = "The model did not answer. Check the connection and try again."
DEFAULT_ACCOUNT_REFUSED = "The provider rejected the account. Check the key or sign in again in Providers."
DEFAULT_NO_CREDIT = "The account has no credit left. Add credit or choose another account in Providers."
DEFAULT_RATE_LIMITED = "The provider is limiting requests, or the account reached its limit. Try again in a moment."
DEFAULT_OVER_BUDGET = "The monthly API budget was reached, or the cost of a call is unknown. Check it in Settings."
UNANSWERED = ("unanswered", DEFAULT_UNANSWERED)
ACCOUNT_REFUSED = ("account_refused", DEFAULT_ACCOUNT_REFUSED)
STATUS_PHRASES = {401: ACCOUNT_REFUSED, 403: ACCOUNT_REFUSED, 402: ("no_credit", DEFAULT_NO_CREDIT),
                  429: ("rate_limited", DEFAULT_RATE_LIMITED)}
DEFAULT_UNTOLD = "I could not say what was done."
DEFAULT_COST_LIMIT = "I stopped: this request reached its limit of US${dollars}. You can change it in Settings."


@dataclass(frozen=True)
class Closing:
    brain: Brain
    report: Report
    projection: PlannerHistory
    snapshot: Snapshot | None
    budget: Budget
    stop: StopFlag
    revision: Revision | None
    ticket: Ticket | None
    account: Callable[[Report], None]
    notes: list[str] = field(default_factory=list)


def record_failure(report: Report, error: BrainError) -> None:
    """Say why the planner failed in the person's language, keeping the service's own reason as the note."""
    phrase = _failure_phrase(error)
    if phrase is None:
        report.error = str(error)
        return

    report.note, report.is_unanswered = redact_line(str(error)), True
    report.error = answer_phrase(report.lang, *phrase)


def _failure_phrase(error: BrainError) -> tuple[str, str] | None:
    if isinstance(error, OverBudget):
        return "over_budget", DEFAULT_OVER_BUDGET

    return STATUS_PHRASES.get(error.status_code) or (UNANSWERED if error.is_passing else None)


def close_report(closing: Closing, write: Callable[[Report], None]) -> None:
    """Let the planner close a task that ended without an answer, then write the report out."""
    attempt("closing", lambda: closing_answer(closing))
    write(closing.report)


def closing_answer(closing: Closing) -> None:
    """Give the user the planner's own closing words, or the local reason when it may not ask."""
    report = closing.report
    if report.is_answer_unchecked and not report.finished:
        report.tell("")
    if report.answer or report.refused:
        return
    if _needs_words(closing):
        report.answer = _reason_or_closing(closing)


def is_written_ahead(report: Report, ran: int) -> bool:
    """Whether an answer follows, in its own reply of `ran` actions, one whose effect nobody has seen yet."""
    in_this_reply = report.actions[len(report.actions) - ran:]

    return any(action.get("verb") in CHANGES_SCREEN for action in in_this_reply)


def _needs_words(closing: Closing) -> bool:
    """Whether a task that ended without an answer still owes the user words.

    A task owes words when it gave up, when it finished but was asked to be told and did not
    answer, or when it simply ended without a done and without a reason of its own.
    """
    report = closing.report
    if report.error:
        return True
    if report.finished:
        return asks_to_be_told(report.transcript, report.lang)

    return bool(closing.brain.cloud and not report.stopped)


def _reason_or_closing(closing: Closing) -> str:
    """The planner's own closing words for a task that ended without one, or the localized reason."""
    if not _can_ask(closing) or not _may_ask(closing):
        return _local_reason(closing)

    answer = _planned_answer(closing)
    if not _still_current(closing):
        return _local_reason(closing)

    return answer or _local_reason(closing)


def _local_reason(closing: Closing) -> str:
    """The localized reason for a task that ended without an answer: its cost limit, gave up, or did not tell."""
    report = closing.report
    if report.error and report.error == closing.budget.spent_note(0.0, report.cost_usd):
        return cost_limit_reason(report.lang, closing.budget.most_usd)

    if report.is_unanswered:
        return report.error

    return untold_reason(report.lang) if report.finished else unfinished_reason(report.lang)


def _can_ask(closing: Closing) -> bool:
    """Whether the task is one the closing request is allowed on: a live cloud task of its own."""
    is_long = closing.budget.long or closing.budget.automatic

    return bool(closing.brain.cloud and is_long and not closing.report.is_unanswered)


def asks_to_be_told(transcript: str, lang: str) -> bool:
    """Whether the request asks for something to be said back, outside any dictated text."""
    from .lang import fold
    said = " ".join(fold(_without_quotations(transcript)).split())
    if not said:
        return False

    return any(_says(said, fold(phrase)) for phrase in _ask_phrases(lang))


def _without_quotations(transcript: str) -> str:
    """The request with every quoted span blanked, so dictated words are never read as intent."""
    spans = quoted.find_spans(transcript)
    if not spans:
        return transcript

    characters = list(transcript)
    for start, end in spans:
        characters[start:end] = " " * (end - start)

    return "".join(characters)


def _ask_phrases(lang: str) -> tuple[str, ...]:
    """The language's ask phrases, or its task markers when it lists none (data/lang/<code>.yaml)."""
    from .lang import load
    try:
        fast = load(lang).fast
    except (KeyError, OSError, ValueError):
        return ()
    if not isinstance(fast, dict):
        return ()
    verbs = fast.get("verbs")
    listed = verbs.get(ASK_INTENT) if isinstance(verbs, dict) else None
    if not isinstance(listed, list) or not listed:
        listed = fast.get("task_markers")
    if not isinstance(listed, list):
        return ()

    return tuple(str(phrase) for phrase in listed)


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
    if not _still_current(closing) or closing.report.stopped:
        return False

    return not closing.budget.is_spent(closing.report.ms_total / 1000, closing.report.cost_usd)


def _still_current(closing: Closing) -> bool:
    """Whether the request is still the live one: not stopped, not replaced by newer words."""
    return not closing.stop.is_set() and not _is_superseded(closing)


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
        lines = list(closing.brain.plan(report.lang, f"{report.transcript.rstrip()} {CLOSE}", closing.snapshot,
                                        _shown(closing), **_notes_of(closing)))
        answers = [action.text.strip() for action in lines if action.verb == "answer" and action.text]
    except (BrainError, OSError, RuntimeError, ValueError):
        return ""
    finally:
        _count_call(closing, before)

    return " ".join(answers) if lines else _plain_words(closing.brain.last)


def _plain_words(call: Call) -> str:
    """What the planner said with no answer line around it: its words count, a broken action line does not."""
    said = " ".join((call.text or "").split())

    return "" if extract_verb(said) in VERBS else said[:MOST_PLAIN_CHARACTERS]


def _shown(closing: Closing) -> list[str]:
    """The history as the last planning turn saw it, with the same projection and windowing."""
    windowed = closing.budget.long or closing.budget.automatic

    return closing.projection.view(windowed=windowed)


def _notes_of(closing: Closing) -> dict[str, list]:
    if "notes" not in inspect.signature(closing.brain.plan).parameters:
        return {}

    return {"notes": closing.notes}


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
    return answer_phrase(lang, "unfinished", DEFAULT_UNFINISHED)


def cost_limit_reason(lang: str, dollars: float) -> str:
    """The localized reason a request ended at its cost limit, with the amount and where to change it."""
    return answer_phrase(lang, "cost_limit", DEFAULT_COST_LIMIT).format(dollars=f"{dollars:g}")


def untold_reason(lang: str) -> str:
    """The localized reason a finished task could not say what it did, from the language pack."""
    return answer_phrase(lang, "untold", DEFAULT_UNTOLD)


def nothing_came(lang: str) -> str:
    """The localized reason a task ended because a wait brought no change."""
    return answer_phrase(lang, "nothing_changed", NOTHING_CAME)


def answer_phrase(lang: str, key: str, fallback: str) -> str:
    from .lang import document
    try:
        answers = document(lang).get("answers") or {}
    except (KeyError, OSError, ValueError):
        return fallback

    return str(answers.get(key) or fallback)
