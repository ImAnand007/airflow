from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from . import environment
from .intelligence.catalog import read_catalog, recommended_model
from .planner import PROVIDERS
from .progress.tracker import STUCK

if TYPE_CHECKING:
    from .progress.tracker import Progress

CLOUD_PROVIDER = "openrouter"
CLOUD_ACCOUNT = "key"
DEFAULT_MODEL = PROVIDERS[CLOUD_PROVIDER]["model"]
# A stuck task upgrades to the account's balanced recommendation, the model the catalog ranks above
# the fast one every task otherwise runs on.
BUILT_IN_ESCALATION_MODEL = recommended_model(read_catalog(), CLOUD_ACCOUNT, "balanced") or DEFAULT_MODEL
ESCALATION_MODEL = environment.variable("ESCALATION_MODEL") or BUILT_IN_ESCALATION_MODEL
INEFFECTIVE_STEPS = 2


class Escalatable(Protocol):
    cloud: bool
    provider: str
    model: str

    def escalate(self, model: str) -> None:
        ...

    def restore(self) -> None:
        ...


def can_escalate(brain: Escalatable) -> bool:
    """Whether this planner may be moved to the escalation model once.

    Only the consented OpenRouter planner, never one the owner chose, and only when the upgrade
    changes something: a stronger model, or the same model asked to think when its turns were
    not reasoning. A local or custom planner keeps what it was given; every value is checked
    against the shipped configuration.
    """
    if not getattr(brain, "cloud", False) or getattr(brain, "provider", "") != CLOUD_PROVIDER:
        return False
    if not (callable(getattr(brain, "escalate", None)) and callable(getattr(brain, "restore", None))):
        return False
    if not getattr(brain, "reasoning", True):
        return True

    model = getattr(brain, "recovery_base", getattr(brain, "model", ""))
    if ESCALATION_MODEL == DEFAULT_MODEL or model == ESCALATION_MODEL:
        return False

    return model == DEFAULT_MODEL or _is_stronger(ESCALATION_MODEL, model)


def _is_stronger(candidate: str, current: str) -> bool:
    """Whether the upgrade target is stronger than the model this planner is using."""
    from .intelligence.policy import strength

    return strength(CLOUD_ACCOUNT, candidate) > strength(CLOUD_ACCOUNT, current)


class Escalation:
    def __init__(self, brain: Escalatable) -> None:
        self.brain = brain
        self.is_used = False

    def should_escalate(self, progress: Progress) -> bool:
        """Whether a detected loop or two ineffective steps in a row ask for the one upgrade.

        A task that already ended, or that failed for any other reason, is never reopened.
        """
        report = progress.report
        if self.is_used or report.finished or report.stopped or report.refused:
            return False
        if report.error:
            return report.error == STUCK
        return progress.ineffective_run >= INEFFECTIVE_STEPS

    def apply(self, progress: Progress) -> None:
        """Move the planner and let the task go on: only the loop it broke out of is cleared."""
        self.is_used = True
        self.brain.escalate(ESCALATION_MODEL)
        report = progress.report
        if report.error == STUCK:
            report.error = ""
            report.repeated = ""
        progress.forget()

    def restore(self) -> None:
        """Put the planner back on its own model for the next task."""
        self.brain.restore()
