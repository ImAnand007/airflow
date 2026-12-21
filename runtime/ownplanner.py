from __future__ import annotations

from typing import Protocol

from . import longtask
from .fast import BRAIN, READY, Step, config
from .routing import activity_like, activity_message

NEEDS_PLANNER = "this goal needs a planner and a readable, non-private page"
DEFAULT_TASK_ROUNDS = 16


class Clause(Protocol):
    intent: str
    text: str
    is_private: bool


def plans_in_cloud(live: object) -> bool:
    """Whether the session's own brain is a cloud planner, as with a planner named on the command line."""
    brain = getattr(getattr(live, "session", None), "brain", None)

    return bool(getattr(brain, "cloud", False))


def as_one_task(steps: list[Step], fired: dict[int, str], text: str) -> list[Step]:
    """The ready clauses before the first open one, then the clauses left to run as one task step.

    A clause that already ran from a partial transcript is not asked again: the task carries the
    remaining clauses, and the lines that ran travel in the history the session builds for it.
    """
    first = next(index for index, step in enumerate(steps) if step.status != READY)
    left = [step for step in steps[first:] if step.index not in fired]
    if not left:
        return steps

    carried = left[0].text if left[0].intent == "task" else text

    return steps[:first] + [Step(left[0].index, "task", BRAIN, None, carried)]


def run_or_refuse(live: object, step: Clause, lang: str, started: float, done: list[str]) -> str:
    """Run a task on the session's own cloud planner, or say why the request cannot be planned.

    Returns:
        An empty text when the task ran and its report was recorded, else the reason to halt.
    """
    if not _can_run(live, step):
        return activity_message(lang) if activity_like(step.text, lang) else NEEDS_PLANNER

    turns = longtask.AutomaticTurns(int(config().get("task_rounds", DEFAULT_TASK_ROUNDS)))
    with live.long_running.held():
        report = live.session.handle(step.text, lang, started, history=done, max_rounds=turns)
    live.brain_reports.append(report)

    return ""


def _can_run(live: object, step: Clause) -> bool:
    if step.intent != "task" or step.is_private or not plans_in_cloud(live):
        return False

    return not live.ex.dry_run and not live._private_front()
