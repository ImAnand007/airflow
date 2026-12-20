from __future__ import annotations

from typing import Protocol

from . import longtask
from .fast import config
from .routing import activity_like, activity_message

NEEDS_PLANNER = "this goal needs a planner and a readable, non-private page"
DEFAULT_TASK_ROUNDS = 16


class Step(Protocol):
    intent: str
    text: str
    is_private: bool


def plans_in_cloud(live: object) -> bool:
    """Whether the session's own brain is a cloud planner, as with a planner named on the command line."""
    brain = getattr(getattr(live, "session", None), "brain", None)

    return bool(getattr(brain, "cloud", False))


def run_or_refuse(live: object, step: Step, lang: str, started: float, done: list[str]) -> str:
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


def _can_run(live: object, step: Step) -> bool:
    if step.intent != "task" or step.is_private or not plans_in_cloud(live):
        return False

    return not live.ex.dry_run and not live._private_front()
