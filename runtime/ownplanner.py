from __future__ import annotations

from typing import Protocol

from . import longtask
from .fast import BRAIN, READY, Step, config
from .lang import warning_words
from .routing import Target, activity_like, activity_message
from .unaided import NEEDS_A_MODEL_KEY

NEEDS_PLANNER = "this goal needs a planner"
NEEDS_MODEL = "needs_model"
DEFAULT_TASK_ROUNDS = 16
DEFAULT_LONGEST_STEP_IN_WORDS = 8


class Clause(Protocol):
    intent: str
    text: str


def is_known(step: Step) -> bool:
    """Whether a clause says by itself what it asks for, so an activity word in it ("play", "turn") means nothing."""
    is_on_screen = bool(step.control or step.ordinal) or step.is_media

    return is_on_screen or (step.status == READY and (bool(step.recipe) or step.intent == "player"))


def plans_in_cloud(live: object) -> bool:
    """Whether the session's own brain is a cloud planner, as with a planner named on the command line."""
    brain = getattr(getattr(live, "session", None), "brain", None)

    return bool(getattr(brain, "cloud", False))


def as_one_task(steps: list[Step], fired: dict[int, str], text: str) -> list[Step]:
    """The ready clauses before the first open one, or before the last, then the rest as one task step.

    A clause that already ran from a partial transcript is not asked again: the task carries the
    remaining clauses, and the lines that ran travel in the history the session builds for it.
    """
    first = next((index for index, step in enumerate(steps) if step.status != READY), len(steps) - 1)
    left = [step for step in steps[first:] if step.index not in fired]
    if not left:
        return steps

    carried = left[0].text if left[0].intent == "task" else text

    return steps[:first] + [Step(left[0].index, "task", BRAIN, None, carried)]


def outgrows_a_step(steps: list[Step], is_addressed: bool) -> bool:
    """Whether what the rules leave open is more than one step: one of several clauses, or a long one.

    What an opening, a search or a playback takes is a name or a query of any length, and a sentence
    with no known verb counts only when it was said to Airflow on purpose. The nth result or a named button
    beside steps that are known is one step on the screen, whatever is asked before or after it.
    """
    left = [step for step in steps if step.status != READY]
    if left and len(steps) > 1:
        return len(left) > 1 or not (left[0].ordinal or _names_a_button(left[0]))

    counted = ("other", "none") if is_addressed else ("other",)
    longest = int(config().get("longest_step_words", DEFAULT_LONGEST_STEP_IN_WORDS))

    return any(step.intent in counted and len(step.text.split()) > longest for step in left)


def _names_a_button(step: Step) -> bool:
    if step.control is None:
        return False

    return step.control.target is Target.NAMED or (step.control.target is Target.CLOSE and bool(step.recipe))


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


def reason_fields(message: str, lang: str) -> dict[str, str]:
    """What tells a client that a request ended because no model is connected, nothing for another error."""
    if message not in (NEEDS_PLANNER, activity_message(lang), warning_words(lang, NEEDS_A_MODEL_KEY)):
        return {}

    return {"reason": NEEDS_MODEL}


def _can_run(live: object, step: Clause) -> bool:
    if step.intent != "task" or not plans_in_cloud(live):
        return False

    return not live.ex.dry_run
