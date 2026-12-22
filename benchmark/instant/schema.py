from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

MODEL = "model"


class Verdict(StrEnum):
    RIGHT = "right"            # the rules did all of it, or left alone what was not for them
    ASKED = "asked"            # nothing wrong ran, and a model was asked
    WRONG = "wrong"            # a line that was not asked for ran


@dataclass(frozen=True)
class Case:
    language: str
    scene: str
    group: str
    said: str
    expected: tuple[tuple[str, ...], ...]     # each step with the lines that are right for it; none for a model's

    @property
    def is_command(self) -> bool:
        """Whether local rules can carry out all of it."""
        return bool(self.expected) and self.expected[-1] != (MODEL,)


@dataclass(frozen=True)
class Heard:
    line: str
    moment: str                # "word 3", "pause" or "end"
    words_left: int            # how many words were still to come
    delay_ms: float            # from the update that carried the last heard word to the line


@dataclass(frozen=True)
class Outcome:
    case: Case
    lines: tuple[Heard, ...]
    asked: tuple[str, ...]     # who was asked: "selector", "planner"
    decision_ms: float         # the rules alone, over the whole sentence
    verdict: Verdict
    is_early: bool             # a wrong line ran before the sentence ended

    @property
    def is_instant(self) -> bool:
        """Whether the command was carried out whole with no model."""
        return self.case.is_command and self.verdict is Verdict.RIGHT
