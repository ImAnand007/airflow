from __future__ import annotations

from threading import Event, Thread

from ..judge.questions import task_done
from .core import Judging
from .evidence import EvidenceRequest, evidence_for


class EarlyDone:
    def __init__(self, judging: Judging, evidence: EvidenceRequest) -> None:
        """Ask whether the task is finished while the planner works on the next round."""
        self._judging = judging
        self._evidence = evidence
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
        return self._finished.is_set()


def start_early(judging: Judging | None, evidence: EvidenceRequest) -> EarlyDone | None:
    """Start the early completion question when a model judge exists."""
    if judging is None:
        return None

    return EarlyDone(judging, evidence).start()
