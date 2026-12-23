from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..judge.questions import task_done
from ..judge.schema import Answer
from ..progress import waiting
from ..progress.tracker import UNVERIFIED, Progress
from ..result import DONE, DRY, NOOP, STALE
from ..snapshot import quote_field
from ..textformat import missed_its_text
from . import restated
from .core import Judging
from .evidence import EvidenceRequest, evidence_for

if TYPE_CHECKING:
    from ..session_types import Report
    from .early import EarlyDone

NOT_DONE = "The check could not see the request completed. Look once more and reply done again if it is complete."
NOT_SEEN = 'What it did not see done: "{missing}".'
NOTHING_DONE = "nothing was done: the planner declared the request finished before any action"
ACT_FIRST = "Nothing has been done yet. Run the action the request needs, or answer why it cannot be done."
SELECT_FIRST = ("The format was pressed, but no step of this task selected the text it is for. If the picture does not show "
                "that text with the format, select it and apply the format to it. Else reply done again.")


@dataclass(frozen=True)
class Completion:
    progress: Progress | None
    evidence: EvidenceRequest
    is_automatic: bool = False
    early: EarlyDone | None = None


SUCCESS_STATUSES = frozenset((DONE, DRY, NOOP))


def report_allows_success(report: Report) -> bool:
    """Whether the report has no stop, refusal, error or final action that did not run."""
    if report.finished or report.stopped or report.refused or report.error:
        return False
    if not report.actions:
        return True
    if report.actions[-1].get("status") in SUCCESS_STATUSES:
        return True

    return _has_fresh_stale_recovery(report)


def _has_fresh_stale_recovery(report: Report) -> bool:
    """Whether only dropped stale lines followed concrete work before the latest fresh replan."""
    if report.actions_at_fresh_replan != len(report.actions):
        return False

    statuses = [action.get("status") for action in report.actions]
    if not statuses or statuses[-1] != STALE:
        return False

    successes = [index for index, status in enumerate(statuses) if status == DONE]
    if not successes:
        return False

    return all(status == STALE for status in statuses[successes[-1] + 1:])


def has_pending_evidence(progress: Progress | None) -> bool:
    """Whether a local effect or edit still needs verification."""
    if progress is None:
        return False

    return progress.awaiting_effect or progress.has_pending_edits


def should_replan(completion: Completion, judging: Judging | None) -> bool:
    """Whether a declared done needs another turn, asking the judge when no goal can verify it."""
    progress = completion.progress
    report = completion.evidence.report
    if report.stopped or report.refused or report.error or report.finished:
        return False
    if not report_allows_success(report):
        report.error = UNVERIFIED
        return False
    if completion.is_automatic and progress is not None and waiting.gave_up(progress):
        if progress.asked_to_act:
            progress.report.error = NOTHING_DONE
            return False
        progress.asked_to_act = True
        progress.history.append(ACT_FIRST)
        return True
    if progress is None:
        report.finished = True
        return False
    if SELECT_FIRST not in progress.history and missed_its_text(report):
        report.answer = ""
        progress.history.append(SELECT_FIRST)
        return True
    if progress.goal is not None or judging is None:
        return progress.request_finish()
    if progress.judge_objection_standing or restated.says_again(report.answer, report.sent_back_answers):
        if _accept_done(progress):
            return True
        if progress.report.finished:
            judging.record_overrule()
        return False

    answer = _answer_to_done(completion, judging)
    if answer is None:
        return progress.request_finish()
    if answer.probability <= judging.not_done_threshold:
        progress.judge_objection_standing = True
        judging.record_objection()
        if completion.is_automatic and report.answer:
            report.sent_back_answers.append(report.answer)
            report.answer = ""
            progress.history.append("Recheck the requested outcome. Continue if there is a clear next step. "
                                    "If blocked, give the specific reason in a new answer.")
        progress.history.append(_objection(answer.missing))
        return True

    return _accept_done(progress)


def _objection(missing: str) -> str:
    """What the planner is told when its done is sent back, with the part that the judge did not see."""
    return f'{NOT_DONE} {NOT_SEEN.format(missing=quote_field(missing))}' if missing else NOT_DONE


def _answer_to_done(completion: Completion, judging: Judging) -> Answer | None:
    """The early check's answer when it saw this same evidence, or else a new one."""
    answer = completion.early.answer_for(completion.evidence) if completion.early is not None else None
    if answer is not None:
        return answer

    return judging.answer(task_done(), evidence_for(completion.evidence), judging.done_timeout_in_seconds)


def _accept_done(progress: Progress) -> bool:
    """Accept a declared done unless a local effect still needs verification."""
    if has_pending_evidence(progress):
        return progress.request_finish()
    progress.report.finished = True

    return False
