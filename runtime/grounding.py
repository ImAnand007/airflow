from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol

from .lang import fold
from .snapshot import Element

MAXIMUM_LABELS = 160
MAXIMUM_LENGTH = 160
MINIMUM_SIMILARITY = 0.29
MINIMUM_LEAD = 0.06
MINIMUM_SINGLE = 0.42


class Encoder(Protocol):
    def similarities(self, command: str, labels: list[str]) -> list[float]: ...


def local_encoder(brain: object) -> Encoder | None:
    """Only use a local selector with explicit support for comparing labels."""
    if getattr(brain, "cloud", True) is not False or not callable(getattr(brain, "similarities", None)):
        return None

    return brain


def words(text: str) -> str:
    """Normalize a label for whole-word comparison."""
    return " ".join(re.findall(r"\w+", fold(text)))


@dataclass(frozen=True)
class Choice:
    element: Element | None = None
    ambiguous: bool = False


def unique(items: list[Element]) -> Choice:
    """Treat repeated matches as ambiguity."""
    return Choice(items[0] if len(items) == 1 else None, len(items) > 1)


@dataclass(frozen=True)
class Query:
    text: str
    encoder: Encoder | None

    def destination(self, items: list[Element]) -> Choice:
        """Require semantic agreement with the final term before activating an entry."""
        match = self.compare(items)
        terms = self.text.split()
        if not match.element or len(terms) < 2:
            return match

        term = terms[-1].strip(".,?!")
        if not term or words(term) in words(match.element.label).split():
            return match

        check = Query(term, self.encoder).compare(items)
        return match if check.element is match.element else Choice(ambiguous=True)

    def compare(self, items: list[Element]) -> Choice:
        """Compare the complete request with all eligible labels, without lexical bonuses."""
        if not self.encoder or not items or len(items) > MAXIMUM_LABELS:
            return Choice()

        labels = [item.label.strip() for item in items]
        if any(not label or len(label) > MAXIMUM_LENGTH for label in labels):
            return Choice()

        scores = self.encoder.similarities(self.text, labels)
        if len(scores) != len(items) or not all(math.isfinite(score) for score in scores):
            return Choice(ambiguous=True)

        best = max(scores)
        if best < (MINIMUM_SINGLE if len(items) == 1 else MINIMUM_SIMILARITY):
            return Choice()

        matches = [item for score, item in zip(scores, items, strict=True) if best - score < MINIMUM_LEAD]
        return unique(matches)
