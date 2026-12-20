from __future__ import annotations

import os
from collections.abc import Sequence
from functools import lru_cache

import yaml

from ..lang import ROOT
from .enums import QuestionKind
from .schema import JudgeError, Question

NAME_TASK_DONE = "task_done"
NAME_STEP_DONE = "step_done"
NAME_NEEDS_REPLAN = "needs_replan"
NAME_ADDRESSED = "addressed"
NAME_INTENT_COMPLETE = "intent_complete"
NAME_OUTCOME = "outcome"
NAME_RISK = "risk"
NAME_TARGET = "target"

PROMPT_FILE = "judge.yaml"
MINIMUM_RISK_LEVELS = 2


@lru_cache(maxsize=1)
def _instructions() -> dict[str, str]:
    with open(os.path.join(ROOT, "data", "prompts", PROMPT_FILE), encoding="utf-8") as file:
        loaded = yaml.safe_load(file) or {}
    if not isinstance(loaded, dict):
        raise JudgeError("the judge instructions must be a mapping of name to text")

    return {str(name): str(instruction) for name, instruction in loaded.items()}


def _instruction(name: str, **values: object) -> str:
    instruction = _instructions().get(name)
    if instruction is None:
        raise JudgeError(f"no instruction for the judge question {name}")

    return instruction.format(**values)


def _predicate(name: str) -> Question:
    return Question(name, QuestionKind.PREDICATE, _instruction(name))


def task_done() -> Question:
    """Ask whether the whole task the person asked for is finished."""
    return _predicate(NAME_TASK_DONE)


def step_done() -> Question:
    """Ask whether the last step had the effect it was meant to have."""
    return _predicate(NAME_STEP_DONE)


def needs_replan() -> Question:
    """Ask whether what is on screen makes the current plan stale."""
    return _predicate(NAME_NEEDS_REPLAN)


def addressed() -> Question:
    """Ask whether this sentence is spoken to the agent."""
    return _predicate(NAME_ADDRESSED)


def intent_complete() -> Question:
    """Ask whether what the person asked for has been carried out."""
    return _predicate(NAME_INTENT_COMPLETE)


def outcome() -> Question:
    """Ask whether a request wants more than a page of results: a choice or an answer."""
    return _predicate(NAME_OUTCOME)


def risk(levels: int) -> Question:
    """Ask for a risk level among `levels` whole-number levels.

    Raises:
        JudgeError: When fewer than two levels are asked for.
    """
    if levels < MINIMUM_RISK_LEVELS:
        raise JudgeError(f"a risk question needs at least {MINIMUM_RISK_LEVELS} levels")

    instructions = _instruction(NAME_RISK, levels=levels, top=levels - 1)
    return Question(NAME_RISK, QuestionKind.SCORE, instructions, levels=levels)


def target(options: Sequence[str]) -> Question:
    """Ask which of `options` the step should act on.

    Raises:
        JudgeError: When no option is given.
    """
    if not options:
        raise JudgeError("a target question needs at least one option")

    instructions = _instruction(NAME_TARGET, options=", ".join(options))
    return Question(NAME_TARGET, QuestionKind.CHOICE, instructions, options=tuple(options))
