from __future__ import annotations

import re

from . import lang as L
from .snapshot import Snapshot
from .textformat import names_its_text

DIGITS = re.compile(r"\d+")
LEAST_AMOUNT = 2     # "one" and "uno" are also articles


def is_beyond_a_press(text: str, code: str, snapshot: Snapshot | None) -> bool:
    """Whether a request says more than one press can carry out: which text a format is for, which has to be selected
    first, or an amount no control on the screen has in its name.

    "Make the title bold" is more than the button Bold, "cut the video at 5 seconds" is more than the menu item Cut,
    and "press 7" is the button 7.
    """
    if names_its_text(text, code):
        return True
    if snapshot is None:
        return False

    shown = {number for element in snapshot.elements for number in DIGITS.findall(f"{element.label} {element.value}")}

    return any(amount not in shown for amount in _amounts(text, code))


def _amounts(text: str, code: str) -> set[str]:
    words = (L.load(code).fast or {}).get("identifier_numbers") or {}
    named = {L.fold(str(word)): int(number) for word, number in words.items()}
    spoken = {str(named[word]) for word in L.fold(text).split() if named.get(word, 0) >= LEAST_AMOUNT}

    return spoken | set(DIGITS.findall(text))
