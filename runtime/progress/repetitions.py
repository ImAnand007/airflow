from __future__ import annotations

import math
import re
from functools import lru_cache

from ..awaited import hint
from ..lang import available, fallbacks, fold, load
from ..phrases import PhraseIndex

_WORD = re.compile(r"\w+")
_LONGEST_NUMBER = 3     # words: "treinta y cinco"


@lru_cache(maxsize=64)
def asked_repetitions(request: str, language: str) -> float:
    """How many times a request asks for something to be done: 0 when it does not say, endless when it gives no number.

    A request to go on until something happens is endless too, since only what is on the screen ends it.
    """
    if hint(request, language):
        return math.inf

    words = _WORD.findall(fold(request))
    codes = [code for code in dict.fromkeys((language, *fallbacks())) if code in available()]

    return max((_told_in(code, words) for code in codes), default=0)


def _told_in(code: str, words: list[str]) -> float:
    listed = load(code).fast.get("repetitions") or {}
    if PhraseIndex(tuple(_WORD.findall(fold(phrase))) for phrase in listed.get("endless") or ()).occurs_in(words):
        return math.inf

    units = {fold(unit) for unit in listed.get("units") or ()}

    return max((_count_before(place, words, code) for place, word in enumerate(words) if word in units), default=0)


def _count_before(place: int, words: list[str], code: str) -> float:
    named = {fold(name): number for name, number in (load(code).fast.get("identifier_numbers") or {}).items()}
    said = [int(word) if word.isdecimal() else named.get(word)
            for word in words[max(0, place - _LONGEST_NUMBER):place]]
    if not said or said[-1] is None:
        return math.inf

    return sum(number for number in said if number is not None)
