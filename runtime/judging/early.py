from __future__ import annotations

from threading import Event, Thread
from typing import TYPE_CHECKING

from ..actions import ParseError, parse_line
from ..judge.questions import task_done
from ..progress import edits
from ..progress.tracker import Progress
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
        self._finished = Event()
        self._thread = Thread(target=self._ask, name="early-done", daemon=True)

    def start(self) -> EarlyDone:
        """Start the question without waiting for its answer."""
        self._thread.start()
        return self

    def _ask(self) -> None:
        probability = self._judging.probability(task_done(), evidence_for(self._evidence),
                                                self._judging.timeout_in_seconds)
        if probability is not None and probability >= self._judging.early_done_threshold:
            self._finished.set()

    def is_finished(self) -> bool:
        """Whether the judge has answered, in time, that the task is finished."""
        report = self._evidence.report
        if not report_allows_success(report) or not self._finished.is_set():
            return False
        if self._progress is not None:
            return not has_pending_evidence(self._progress)

        return not _awaits_readback(report)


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
