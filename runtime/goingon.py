from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Concatenate, Protocol

from .closing import answer_phrase, record_failure
from .errorlog import write_down
from .errors import BrainError
from .revision import Revision, Ticket
from .session_types import Report
from .stopflag import StopFlag

BROKE_OFF = ("reply   -> this Mac failed here and starts again on this request: the lines above are what was done before, so do "
             "not do them again. Go on from what the screen shows now.")
DEFAULT_BROKE = "Something in Airflow failed, so I could not finish."
KEPT = ("forbid", "permit", "max_rounds")        # of what a request was given: the rest was of a screen that is gone
ADDED = ("cloud_calls", "cost_usd", "ms_total", "pictures", "sent_again", "stale_kept", "stale_dropped", "judge_calls",
         "judge_ms", "judge_fallbacks", "judge_objections", "judge_overruled")
JOINED = ("actions", "brain_calls", "picture_ms", "settle_ms", "picture_failures")


class Executor(Protocol):
    dry_run: bool
    stop: StopFlag


class Host(Protocol):
    brain: object
    ex: Executor
    told_before_it_broke: list[str] | None      # what the planner knew when this Mac failed, None when it did not
    used_usd: float                              # by the part of the request before that
    revision: Revision | None

    def _was_superseded(self, ticket: Ticket | None) -> bool: ...


def record_fault(report: Report, error: Exception, history: list[str]) -> list[str] | None:
    """Say in the report why a request ended early.

    Returns:
        What the planner had been told, for a fault of this Mac that another try may not meet; None for one of the planner.
    """
    if isinstance(error, BrainError):
        record_failure(report, error)
        return None

    write_down("task", error)
    report.error, report.is_unanswered = broke_reason(report.lang), True

    return list(history)


def broke_reason(lang: str) -> str:
    """What the person is told when something on this Mac failed, in their language."""
    return answer_phrase(lang, "broke", DEFAULT_BROKE)


def goes_on[Session: Host, **Given](
    handle: Callable[Concatenate[Session, str, str, float | None, list[str] | None, Given], Report],
) -> Callable[..., Report]:
    """Have a request that a fault of this Mac ended go on once, with what was done before it in the planner's history."""

    @wraps(handle)
    def handled(session: Session, transcript: str, lang: str, t0: float | None = None, history: list[str] | None = None,
                *given: Given.args, **named: Given.kwargs) -> Report:
        session.told_before_it_broke, session.used_usd = None, 0.0
        ticket = session.revision.ticket() if session.revision is not None else None
        report = handle(session, transcript, lang, t0, history, *given, **named)
        told, session.told_before_it_broke = session.told_before_it_broke, None
        is_over = session.ex.stop.is_set() or session._was_superseded(ticket)
        if told is None or is_over or session.ex.dry_run or not getattr(session.brain, "cloud", False):
            return report

        session.used_usd = report.cost_usd
        kept = {name: named[name] for name in KEPT if name in named}

        return _as_one(report, handle(session, transcript, lang, t0, [*told, BROKE_OFF], **kept))

    return handled


def _as_one(before: Report, after: Report) -> Report:
    """The report of a request that went on: how it ended, with all that was done and spent in both parts."""
    for name in ADDED:
        setattr(after, name, round(getattr(before, name) + getattr(after, name), 6))
    for name in JOINED:
        setattr(after, name, getattr(before, name) + getattr(after, name))
    if after.ms_to_first_action is None or before.ms_to_first_action is not None:
        after.ms_to_first_action = before.ms_to_first_action

    return after
