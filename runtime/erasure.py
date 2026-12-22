from __future__ import annotations

from collections.abc import Sequence

from .actions import Action
from .actiontiming import EFFECT_VERBS, extract_verb
from .result import FAILED, STALE
from .safety import is_erase

RESULT_MARK = "   -> "
NOT_RUN = (f"{STALE}: ", f"{FAILED}: ", "not run: ")
NOTHING_ERASED = (
    "The last {step} did not run: it erased nothing. See in the newest screen what is selected now, select again what is to "
    "be erased, and only then send it once.")


def hint(history: Sequence[str]) -> str:
    """What is known of the last step when it was an erase that was held back, or an empty text."""
    last = next((entry for entry in reversed(history) if extract_verb(entry) in EFFECT_VERBS), "")
    step, _, outcome = last.partition(RESULT_MARK)

    return NOTHING_ERASED.format(step=step) if erases(step) and outcome.startswith(f"{STALE}: ") else ""


def steps_that_ran(history: Sequence[str]) -> list[str]:
    """The steps of a task that did something, without what each one brought up."""
    parted = [entry.partition(RESULT_MARK) for entry in history if extract_verb(entry) in EFFECT_VERBS]

    return [step for step, _, outcome in parted if not outcome.startswith(NOT_RUN)]


def erases(step: str) -> bool:
    """Whether a step is a key that erases what is selected."""
    verb, _, keys = step.partition(" ")

    return is_erase(Action(verb, text=keys))
