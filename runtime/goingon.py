from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace
from functools import wraps
from typing import TYPE_CHECKING, Concatenate, Protocol

from .briefing import Briefing
from .closing import answer_phrase, record_failure
from .errors import BrainError
from .failuretrace import record
from .mishaps import attempt
from .notebook import PageReads
from .session_types import Report

if TYPE_CHECKING:
    from .executor import Executor
    from .longtask import Budget
    from .mishaps import Mishaps
    from .revision import Ticket

BROKE_OFF = ("reply   -> this Mac failed here and starts again on this request. The lines above were done before, and "
             "maybe one more: do not do them again. Go on from what the screen shows now.")
DEFAULT_BROKE = "Something in Airflow failed, so I could not finish."
KEPT = ("forbid", "permit", "max_rounds")        # of what a request was given: the rest was of a screen that is gone


class Pumper(Protocol):
    def pump(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class Notes:
    reads: PageReads
    brief: Briefing


@dataclass(frozen=True)
class FirstPart:
    report: Report
    notes: Notes                 # what was read and written down for later turns
    told: list[str]              # what the planner knew when this Mac failed
    budget: Budget               # what it was allowed, with what its progress and its waits had come to


class ResumedSession:
    ex: Executor
    brain: object
    reader: Pumper
    settle_s: float
    broke_off: FirstPart | None = None       # of the request that runs, once this Mac failed in it
    goes_on_from: FirstPart | None = None    # of a request that was started again
    _notes: Notes | None = None

    def _begin_report(self, lang: str, transcript: str, is_cloud: bool) -> Report:
        """The report of a request: a new one, or the one of its first part with all that was done, told and spent."""
        if self.goes_on_from is None:
            return Report(lang=lang, transcript=transcript, is_cloud_plan=is_cloud)

        before = self.goes_on_from.report

        return replace(before, actions=list(before.actions), brain_calls=list(before.brain_calls),
                       sent_back_answers=list(before.sent_back_answers), picture_failures=list(before.picture_failures),
                       error="", is_unanswered=False, actions_at_fresh_replan=None, seen=None)

    def _begin_notes(self, transcript: str) -> tuple[PageReads, Briefing]:
        """What a request keeps for its later turns: nothing yet, or what its first part had."""
        before = self.goes_on_from
        self._notes = Notes(PageReads(), Briefing(transcript)) if before is None else before.notes

        return self._notes.reads, self._notes.brief

    def _spent_seconds(self) -> float:
        """How long the first part of the request took, which counts against its time limit."""
        return self.goes_on_from.report.ms_total / 1000 if self.goes_on_from is not None else 0.0

    def _with_its_time(self, budget: Budget) -> Budget:
        """The budget of a request, with the time and the waits that its first part had come to be allowed."""
        if self.goes_on_from is None:
            return budget

        before = self.goes_on_from.budget
        budget.limits, budget.longest_s = before.limits, before.longest_s
        if before.long:
            budget.lengthen()

        return budget

    def _record_fault(self, report: Report, error: Exception, mishaps: Mishaps, budget: Budget) -> None:
        """Say in the report why a request ended early, and keep what it takes to go on after a fault of this Mac."""
        if isinstance(error, BrainError):
            record_failure(report, error)
            return

        record("task", error)
        if report.finished or report.stopped or report.refused or report.error:
            return

        report.error, report.is_unanswered = broke_reason(report.lang), True
        if self.goes_on_from is None:
            notes = replace(self._notes, reads=deepcopy(self._notes.reads))      # the end of this part clears its own
            self.broke_off = FirstPart(report, notes, mishaps.told(), budget)

    def _starts_again(self, ticket: Ticket | None) -> bool:
        """Whether the request goes on after a fault, so that its first part is neither closed nor written out."""
        is_over = self.ex.stop.is_set() or self._was_superseded(ticket)
        if is_over or self.ex.dry_run or not getattr(self.brain, "cloud", False):
            self.broke_off = None

        return self.broke_off is not None


def broke_reason(lang: str) -> str:
    """What the person is told when something on this Mac failed, in their language."""
    return answer_phrase(lang, "broke", DEFAULT_BROKE)


def goes_on[Session: ResumedSession, **Given](
    handle: Callable[Concatenate[Session, str, str, float | None, list[str] | None, Given], Report],
) -> Callable[..., Report]:
    """Have a request that a fault of this Mac ended go on once, as one request, from what was done before it."""

    @wraps(handle)
    def handled(session: Session, transcript: str, lang: str, t0: float | None = None,
                history: list[str] | None = None, *given: Given.args, **named: Given.kwargs) -> Report:
        session.broke_off = session.goes_on_from = None
        try:
            report = handle(session, transcript, lang, t0, history, *given, **named)
            if session.broke_off is None:
                return report

            session.goes_on_from, session.broke_off = session.broke_off, None
            attempt("settling", lambda: session.reader.pump(session.settle_s))     # what ran last may not show yet
            kept = {name: named[name] for name in KEPT if name in named}

            return handle(session, transcript, lang, t0, [*session.goes_on_from.told, BROKE_OFF], **kept)
        finally:
            session.goes_on_from = session._notes = None

    return handled
