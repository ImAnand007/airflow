from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..chain import unexpected_change
from ..judge.questions import needs_replan
from .core import Judging
from .evidence import EvidenceRequest, evidence_for

if TYPE_CHECKING:
    from ..snapshot import Snapshot


@dataclass(frozen=True)
class Change:
    evidence: EvidenceRequest
    before: Snapshot | None = None


def asks_for_a_new_plan(change: Change, judging: Judging | None, is_private: bool) -> bool | None:
    """Whether an unexplained change needs a new plan; None when it is explained or unasked."""
    if judging is None or is_private or not unexpected_change(change.before, change.evidence.snapshot):
        return None

    probability = judging.probability(needs_replan(), evidence_for(change.evidence),
                                      judging.timeout_in_seconds)
    if probability is None:
        return None

    return probability >= judging.replan_threshold
