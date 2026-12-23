from __future__ import annotations


def is_clean_and_empty(selector: object) -> bool:
    """Whether the local selector answered nothing cleanly, not by error or uncertainty."""
    last = getattr(selector, "last", None)
    if last is None:
        return False
    if getattr(last, "skipped", False) or getattr(last, "cut", False) or getattr(last, "errors", None):
        return False

    confidence, needed = getattr(last, "confidence", None), getattr(selector, "min_confidence", None)
    if type(confidence) not in (int, float) or type(needed) not in (int, float):
        return False

    return 0 <= needed <= confidence <= 1
