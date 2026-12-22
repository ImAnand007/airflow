from __future__ import annotations

import re

from . import strictness

FIGURES = re.compile(r"[\d.,:%+\-\s]+")


def is_same_name(before: str, now: str) -> bool:
    """Whether a control kept its name, or only a figure in it moved on: a price, a clock, a count ("Buy at 28.86")."""
    if before == now:
        return True
    if strictness.is_strict():
        return False
    words = FIGURES.sub(" ", before).strip()

    return bool(words) and words == FIGURES.sub(" ", now).strip()
