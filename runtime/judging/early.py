from __future__ import annotations

from threading import Thread
from typing import TYPE_CHECKING

from ..actions import Action, ParseError, parse_line
from ..asking import wants_words
from ..judge.questions import task_done
from ..judge.schema import Answer
from ..progress import edits
from ..progress.tracker import Progress
from ..reacting.asked import asked_for
from ..textformat import missed_its_text
from .completion import has_pending_evidence, report_allows_success
from .core import Judging
from .evidence import EvidenceRequest, evidence_for

if TYPE_CHECKING:
    from ..session_types import Report


class EarlyDone:
    def __init__(self, judging: Judging, evidence: EvidenceRequest,
                 progress: Progress | None = None) -> None:
        """Ask whether the task is finished while the planner works on the next round."""
        self._judging = judging
        self._evidence = evidence
        self._progress = progress
        self._actions_when_asked = len(evidence.report.actions)
        self._answer: Answer | None = None
        self._thread = Thread(target=self._ask, name="early-done", daemon=True)

    def start(self) -> EarlyDone:
        """Start the question without waiting for its answer."""
        self._thread.start()
        return self

    def _ask(self) -> None:
        self._answer = self._judging.answer(task_done(), evidence_for(self._evidence), self._judging.timeout_in_seconds)

    def is_finished(self) -> bool:
        """Whether the judge has answered, in time, that the task is finished."""
        report = self._evidence.report
        answer = self._answer
        if answer is None or answer.probability < self._judging.early_done_threshold:
            return False
        if not report_allows_success(report) or missed_its_text(report):
            return False
        if self._progress is not None:
            return not has_pending_evidence(self._progress)

        return not _awaits_readback(report)

    def ends_before(self, action: Action) -> bool:
        """End the task before a line it no longer needs: never before an answer, nor while words are owed or rounds
        of something to click may be left, which one look at the screen does not tell."""
        report = self._evidence.report
        if action.verb == "answer" or not self.is_finished():
            return False
        if action.verb != "done" and not report.answer and wants_words(report.transcript, report.lang):
            return False
        if action.verb != "done" and asked_for(report.transcript, report.lang) is not None:
            return False

        return self._end()

    def ends_with_the_answer(self) -> bool:
        """End the task on the answer just told, unless more was done than what the judge saw.

        A judge still at work is waited for: another turn of the planner takes longer.
        """
        if len(self._evidence.report.actions) != self._actions_when_asked:
            return False

        self._wait()
        self._evidence.report.is_answer_last = self.is_finished()

        return self._evidence.report.is_answer_last and self._end()

    def _end(self) -> bool:
        self._evidence.report.finished = self._evidence.report.early_done = True

        return True

    def answer_for(self, evidence: EvidenceRequest) -> Answer | None:
        """The answer to this same evidence, waiting while it is in flight, or None when it must be asked."""
        if not self._was_asked_about(evidence):
            return None

        self._wait()

        return self._answer

    def _wait(self) -> None:
        self._thread.join(min(self._judging.timeout_in_seconds, self._judging.done_timeout_in_seconds))

    def _was_asked_about(self, evidence: EvidenceRequest) -> bool:
        asked = self._evidence

        return (evidence.report is asked.report and evidence.snapshot is asked.snapshot
                and evidence.picture is asked.picture
                and len(evidence.report.actions) == self._actions_when_asked)


def _awaits_readback(report: Report) -> bool:
    """Whether the last action can still need local verification of a native edit."""
    if not report.actions:
        return False

    recorded = report.actions[-1]
    try:
        action = parse_line(str(recorded.get("line") or ""))
    except ParseError:
        return True
    if action is None:
        return False
    kind = str(recorded.get("kind") or "")
    if action.verb == "type":
        return True
    if action.verb == "press":
        return kind in edits.TOGGLES or kind in edits.SELECTIONS
    if action.verb == "key":
        return action.text in edits.ARROWS

    return action.verb == "drag"


def start_early(judging: Judging | None, evidence: EvidenceRequest,
                progress: Progress | None = None) -> EarlyDone | None:
    """Start the early completion question when a model judge exists."""
    if judging is None:
        return None

    return EarlyDone(judging, evidence, progress).start()
