from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from . import environment
from .awaited import is_live
from .intelligence.catalog import read_catalog, recommended_model
from .planner import PROVIDERS
from .progress.tracker import STUCK

if TYPE_CHECKING:
    from .progress.tracker import Progress
    from .session_types import Report

CLOUD_PROVIDER = "openrouter"
CLOUD_ACCOUNT = "key"
DEFAULT_MODEL = PROVIDERS[CLOUD_PROVIDER]["model"]
# A stuck task upgrades to the account's balanced recommendation, the model the catalog ranks above
# the fast one every task otherwise runs on.
BUILT_IN_ESCALATION_MODEL = recommended_model(read_catalog(), CLOUD_ACCOUNT, "balanced") or DEFAULT_MODEL
ESCALATION_MODEL = environment.variable("ESCALATION_MODEL") or BUILT_IN_ESCALATION_MODEL
INEFFECTIVE_STEPS = 2
# A rescue is a bounded attempt, not the task's new model: a task that stays stuck past these rounds
# ends there instead of paying for the stronger model for the rest of its turns.
RESCUE_ROUNDS = 2
# A task that has to act in time has a stronger model already, and there is no second try once it is given up.
LIVE_RESCUE_ROUNDS = 8


def rescue_rounds(is_live: bool = False) -> int:
    """How many rounds the stuck-task rescue may run (data/fast.yaml: escalation.rounds, escalation.live_rounds)."""
    from .fast import config

    limits = config().get("escalation") or {}

    return int(limits.get("live_rounds") or LIVE_RESCUE_ROUNDS) if is_live else int(limits.get("rounds") or RESCUE_ROUNDS)


class Escalatable(Protocol):
    cloud: bool
    provider: str
    model: str

    def escalate(self, model: str) -> None:
        ...

    def restore(self) -> None:
        ...


def can_escalate(brain: Escalatable) -> bool:
    """Whether this planner may be moved to the escalation model.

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
    def __init__(self, brain: Escalatable, rounds: int | None = None) -> None:
        """Keep the planner and the rescue's round limit, from the data file unless one is given."""
        self.brain = brain
        self.round_limit = rescue_rounds() if rounds is None else rounds
        self.has_run = False
        self.is_active = False
        self.rounds_run = 0
        self._seeks_new_places = False

    @classmethod
    def for_request(cls, brain: Escalatable, request: str, language: str) -> Escalation | None:
        """The rescue of a request, longer when it has to act in time; None for a planner that cannot be moved."""
        return cls(brain, rescue_rounds(is_live(request, language))) if can_escalate(brain) else None

    def advance(self, progress: Progress) -> bool:
        """Decide the rescue for this round: enter it, keep it going, hand the task back or give up.

        Returns:
            True when the round goes on, whether the rescue plans it or the task was handed back
            to its own model, after a rescue round that changed the screen or went on watch or, for a
            task that went in circles, once the rescue opens no new place; False when the task ends
            here, as stuck or for a reason it already carries.
        """
        report = progress.report
        if report.finished or report.stopped or report.refused:
            return False
        if report.error and report.error != STUCK:
            return False
        has_left_the_loop = progress.trips.is_left_for_a_wait
        if self.is_active and self._seeks_new_places and not has_left_the_loop:
            return self._go_on_seeking(progress)
        if self.is_active and (progress.saw_effect or has_left_the_loop):
            self._hand_back(progress)
            return True
        if not self._may_take_over(progress):
            return False

        self._enter(progress)

        return True

    def planned(self) -> None:
        """Count the round the rescue is about to plan, so a round it never plans is not charged."""
        if self.is_active:
            self.rounds_run += 1

    def may_continue(self) -> bool:
        """Whether the rescue could still plan another round, before its bound is spent."""
        if not self.is_active:
            return not self.has_run

        return self.rounds_run < self.round_limit

    def _may_take_over(self, progress: Progress) -> bool:
        if not self.is_active:
            return not self.has_run and self._is_needed(progress)
        if self.rounds_run >= self.round_limit:
            self._give_up(progress)
            return False

        return True

    def _go_on_seeking(self, progress: Progress) -> bool:
        """Keep the rescue of a task that went in circles while it opens new places, and never end the task."""
        if progress.trips.opened_new_place:
            self.rounds_run = 0
        if self.rounds_run >= self.round_limit:
            self._hand_back(progress)
        else:
            self._enter(progress)

        return True

    @staticmethod
    def _is_needed(progress: Progress) -> bool:
        if progress.report.error == STUCK or progress.trips.is_going_round:
            return True

        return progress.ineffective_run >= INEFFECTIVE_STEPS

    def _enter(self, progress: Progress) -> None:
        if not self.is_active:
            self.is_active, self.has_run = True, True
            self._seeks_new_places = progress.report.error != STUCK and progress.trips.is_going_round
            self.brain.escalate(ESCALATION_MODEL)
        self._clear_loop(progress.report)
        progress.forget()

    @staticmethod
    def _clear_loop(report: Report) -> None:
        """Drop the loop this round broke out of, never another failure."""
        if report.error == STUCK:
            report.error = ""
            report.repeated = ""

    def _hand_back(self, progress: Progress) -> None:
        """A round of the rescue left the loop: the task goes on with its own model."""
        self.is_active = False
        self.brain.restore()
        self._clear_loop(progress.report)

    @staticmethod
    def _give_up(progress: Progress) -> None:
        """The rescue ran its rounds without an effect: the task ends as stuck."""
        progress.report.error = STUCK

    def restore(self) -> None:
        """Put the planner back on its own model for the next task."""
        self.is_active = False
        self.brain.restore()
