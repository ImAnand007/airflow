from __future__ import annotations

from dataclasses import dataclass

from ..judge.questions import task_done
from ..progress.tracker import Progress
from .core import Judging
from .evidence import EvidenceRequest, evidence_for

NOT_DONE = "The check could not see the request completed. Look once more and reply done again if it is complete."
NOTHING_DONE = "nothing was done: the planner declared the request finished before any action"
ACT_FIRST = "Nothing has been done yet. Run the action the request needs, or answer why it cannot be done."


@dataclass(frozen=True)
class Completion:
    progress: Progress | None
    evidence: EvidenceRequest
    is_private: bool = False
    is_automatic: bool = False


def should_replan(completion: Completion, judging: Judging | None) -> bool:
    """Whether a declared done needs another turn, asking the judge when no goal can verify it."""
    progress = completion.progress
    if completion.is_automatic and progress is not None and progress.gave_up():
        if progress.asked_to_act:
            progress.report.error = NOTHING_DONE
            return False
        progress.asked_to_act = True
        progress.history.append(ACT_FIRST)
        return True
    if progress is None:
        completion.evidence.report.finished = True
        return False
    if progress.goal is not None or judging is None or completion.is_private:
        return progress.request_finish()
    if progress.judge_objection_standing:
        judging.record_overrule()
        progress.report.finished = True
        return False

    probability = judging.probability(task_done(), evidence_for(completion.evidence),
                                      judging.done_timeout_in_seconds)
    if probability is None:
        return progress.request_finish()
    if probability >= judging.done_threshold:
        progress.report.finished = True
        return False
    if probability <= judging.not_done_threshold:
        progress.judge_objection_standing = True
        judging.record_objection()
        progress.history.append(NOT_DONE)
        return True

    progress.report.finished = True
    return False
