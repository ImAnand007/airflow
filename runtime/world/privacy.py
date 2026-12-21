from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import cache

from ..grounding import words
from ..lang import available, document, fold

PERSONAL = re.compile(r"@|\d(?:[\s.-]?\d){5,}")      # an email, or a telephone, card or account number
FILE_NAME = re.compile(r"\w\.(?=[a-z0-9]*[a-z])[a-z0-9]{2,5}\b", re.IGNORECASE)

_AMOUNT = re.compile(r"\d[.,]\d|\d\s?%")
_DATE = re.compile(r"\d[/:]\d|\d-\d{1,2}-\d|\b(?:19|20)\d\d\b")
_SHORTEST_ABBREVIATION = 3                           # of a month or a weekday: "Dec 22"


def is_content(label: str) -> bool:
    """Whether a label looks like something of the user and not a control of the app: a file, an amount or a date."""
    if FILE_NAME.search(label) or _AMOUNT.search(label) or _DATE.search(label):
        return True
    if not any(character.isdigit() for character in label):
        return False

    return any(unicodedata.category(character) == "Sc" for character in label) or _names_a_day(label)


def mentions(label: str, private: Iterable[str]) -> bool:
    """Whether a label repeats a value of the user or part of one, holds personal data or looks like a placeholder."""
    if "{" in label or PERSONAL.search(label):
        return True
    shown, said = words(label), [words(value) for value in private]
    is_part = " " in shown and any(shown in value for value in said)

    return is_part or any(f" {value} " in f" {shown} " for value in said if value)


def _names_a_day(label: str) -> bool:
    spoken = [word for word in words(label).split() if len(word) >= _SHORTEST_ABBREVIATION]

    return any(name.startswith(word) for word in spoken for name in _calendar_names())


@cache
def _calendar_names() -> frozenset[str]:
    """The months and weekdays of every language: an app may not speak the language of the user."""
    fast = [document(code)["fast"] for code in available()]

    return frozenset(fold(str(name)) for block in fast for listed in ("months", "weekdays")
                     for name in block.get(listed) or ())
