from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .enums import QuestionKind


class JudgeError(Exception):
    pass


@dataclass(frozen=True)
class Question:
    name: str
    kind: QuestionKind
    instructions: str
    options: tuple[str, ...] = ()
    levels: int = 0


@dataclass(frozen=True)
class Evidence:
    text: str = ""
    picture: str | None = None


@dataclass(frozen=True)
class Answer:
    name: str
    probability: float | None = None
    choice: str | None = None
    score: float | None = None
    missing: str = ""       # what a predicate that does not hold still lacks, in the judge's few words
    latency_ms: float = 0.0
    backend: str = ""


@runtime_checkable
class Judge(Protocol):
    name: str

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        """Answer every question in order, one Answer per Question.

        Raises:
            JudgeError: when the backend cannot answer in time or replies with nothing usable.
        """
        ...
