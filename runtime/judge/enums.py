from __future__ import annotations

from enum import StrEnum


class QuestionKind(StrEnum):
    PREDICATE = "predicate"
    CHOICE = "choice"
    SCORE = "score"
