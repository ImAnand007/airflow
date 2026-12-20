from __future__ import annotations

from collections.abc import Sequence

from ..judge.local import LocalJudge
from ..judge.schema import Answer


def model_probability(answers: Sequence[Answer], name: str) -> float | None:
    """The model's probability for the question, or None when only the local judge answered."""
    answer = next((candidate for candidate in answers if candidate.name == name), None)
    if answer is None or answer.backend == LocalJudge.name:
        return None

    return answer.probability
