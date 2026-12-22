from __future__ import annotations

import re

from . import strictness
from .rows import ROW_KINDS
from .snapshot import Element

FIGURES = re.compile(r"[\d.,:%+\-\s]+")
PART_SEPARATOR = " | "


def is_same_name(before: str, now: str) -> bool:
    """Whether a control kept its name, or only a figure in it moved on: a price, a clock, a count ("Buy at 28.86")."""
    if before == now:
        return True
    if strictness.is_strict():
        return False
    words = FIGURES.sub(" ", before).strip()

    return bool(words) and words == FIGURES.sub(" ", now).strip()


def is_same_element_name(before: Element, now: Element) -> bool:
    """Whether a control kept its name but for a live figure. A row begins with what tells it from the others of its
    list ("Order 1001 | new"), so that part is the same to the letter."""
    first, first_now = (element.label.split(PART_SEPARATOR, 1)[0] for element in (before, now))
    if before.kind in ROW_KINDS and first != first_now:
        return False

    return is_same_name(before.label, now.label)
