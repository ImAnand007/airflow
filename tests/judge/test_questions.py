from __future__ import annotations

import os

import pytest
import yaml

from runtime.judge import questions
from runtime.judge.enums import QuestionKind
from runtime.judge.schema import JudgeError
from runtime.lang import ROOT


def _shipped_instructions() -> dict[str, str]:
    with open(os.path.join(ROOT, "data", "prompts", "judge.yaml"), encoding="utf-8") as file:
        loaded = yaml.safe_load(file)

    return {str(name): str(instruction) for name, instruction in loaded.items()}


def test_the_data_file_holds_one_instruction_per_question_name() -> None:
    assert set(_shipped_instructions()) == {
        questions.NAME_TASK_DONE, questions.NAME_STEP_DONE, questions.NAME_NEEDS_REPLAN,
        questions.NAME_ADDRESSED, questions.NAME_INTENT_COMPLETE, questions.NAME_OUTCOME,
        questions.NAME_RISK, questions.NAME_TARGET,
    }


def test_every_predicate_builder_takes_its_wording_from_the_data_file() -> None:
    shipped = _shipped_instructions()
    built = {
        questions.NAME_TASK_DONE: questions.task_done(),
        questions.NAME_STEP_DONE: questions.step_done(),
        questions.NAME_NEEDS_REPLAN: questions.needs_replan(),
        questions.NAME_ADDRESSED: questions.addressed(),
        questions.NAME_INTENT_COMPLETE: questions.intent_complete(),
        questions.NAME_OUTCOME: questions.outcome(),
    }

    for name, question in built.items():
        assert question.kind is QuestionKind.PREDICATE
        assert question.instructions == shipped[name].strip()


def test_risk_formats_its_levels_into_the_instruction() -> None:
    question = questions.risk(4)

    assert question.kind is QuestionKind.SCORE
    assert question.levels == 4
    assert "on 4 levels" in question.instructions
    assert "3 is the riskiest" in question.instructions


def test_target_carries_and_lists_its_options() -> None:
    question = questions.target(["notes", "calendar"])

    assert question.kind is QuestionKind.CHOICE
    assert question.options == ("notes", "calendar")
    assert "notes, calendar" in question.instructions


def test_risk_needs_at_least_two_levels() -> None:
    with pytest.raises(JudgeError):
        questions.risk(1)


def test_target_needs_at_least_one_option() -> None:
    with pytest.raises(JudgeError):
        questions.target([])
