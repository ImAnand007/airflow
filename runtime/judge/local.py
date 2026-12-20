from __future__ import annotations

from collections.abc import Sequence

from .enums import QuestionKind
from .questions import MINIMUM_RISK_LEVELS, NAME_NEEDS_REPLAN, NAME_OUTCOME
from .schema import Answer, Evidence, Question

UNKNOWN_PROBABILITY = 0.5
NO_PROBABILITY = 0.0
NO_PROBABILITY_NAMES = (NAME_NEEDS_REPLAN, NAME_OUTCOME)
NO_RISK_LEVEL = 0.0
RISK_CONTEXT_KEYS = ("trash_names", "installation_folders", "search_labels", "checkout_words",
                     "commit_labels", "password_labels", "terminal_words")


class LocalJudge:
    name = "local"

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        """Answer every question in order with a fixed local rule, never raising."""
        return [self._answer(question, evidence.text) for question in questions]

    def _answer(self, question: Question, evidence_text: str) -> Answer:
        if question.kind is QuestionKind.CHOICE:
            return Answer(name=question.name, backend=self.name)
        if question.kind is QuestionKind.SCORE:
            return Answer(name=question.name, score=_risk_level(question.levels, evidence_text),
                          backend=self.name)

        return Answer(name=question.name, probability=_probability(question.name), backend=self.name)


def _probability(name: str) -> float:
    return NO_PROBABILITY if name in NO_PROBABILITY_NAMES else UNKNOWN_PROBABILITY


def _risk_level(levels: int, evidence_text: str) -> float:
    if levels < MINIMUM_RISK_LEVELS or not evidence_text:
        return NO_RISK_LEVEL
    if _has_risk_words(evidence_text):
        return float(levels - 1)

    return NO_RISK_LEVEL


def _has_risk_words(evidence_text: str) -> bool:
    from .. import safety
    if safety.label_risk(evidence_text):
        return True

    return any(safety.matches(key, evidence_text) for key in RISK_CONTEXT_KEYS)
