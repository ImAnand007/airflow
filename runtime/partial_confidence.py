from __future__ import annotations

import math


def partial_confidence(update: object) -> float:
    """Return the last word's confidence, or 0.0 when it is missing or invalid."""
    words = getattr(update, "words", None)
    if not isinstance(words, (list, tuple)) or not words:
        return 0.0

    last_word = words[-1]
    if not isinstance(last_word, (list, tuple)) or len(last_word) < 2:
        return 0.0

    return _valid_score(last_word[1])


def _valid_score(confidence: object) -> float:
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return 0.0

    if confidence < 0.0 or confidence > 1.0 or not math.isfinite(confidence):
        return 0.0

    score = float(confidence)

    return 0.0 if score == 0.0 else score
