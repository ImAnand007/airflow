from __future__ import annotations

from collections.abc import Sequence

from ..judge.local import LocalJudge
from ..judge.schema import Answer


def model_answer(answers: Sequence[Answer], name: str) -> Answer | None:
    """The model's answer to a question of probability, or None when only the local judge answered."""
    answer = next((candidate for candidate in answers if candidate.name == name), None)
    if answer is None or answer.backend == LocalJudge.name or answer.probability is None:
        return None

    return answer
