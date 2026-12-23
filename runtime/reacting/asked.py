from __future__ import annotations

import re
from enum import Enum, auto
from functools import cache

from .. import awaited
from ..lang import available, document, fallbacks, fold
from ..phrases import PhraseIndex

BLOCK = "reacting"
WORDS_TO_THE_COLOR = 3               # "turns to a light green"
WORD = re.compile(r"[\w']+")


class Asked(Enum):
    THINGS = auto()          # what comes up one after another
    COLOR = auto()           # one surface that turns a color
    EITHER = auto()          # how fast the person, or the Mac, reacts


def asked_for(request: str, language: str) -> Asked | None:
    """What of a request has to be clicked faster than a model answers, None when nothing has."""
    return next(filter(None, (_asked_in(request, code) for code in dict.fromkeys((language, *fallbacks())))), None)


def is_of_what_comes(request: str, language: str) -> bool:
    """Whether a request is about what is not on the screen yet: a condition, or things that come up later."""
    return awaited.depends_on_a_condition(request, language) or asked_for(request, language) is not None


def _asked_in(request: str, code: str) -> Asked | None:
    if code not in available():
        return None

    words = WORD.findall(fold(request))

    def says(role: str) -> bool:
        return _phrases(code, role).occurs_in(words)

    if says("reactions"):
        return Asked.EITHER
    if not says("clicks"):
        return None
    if says("coming") or (says("each") and says("coming_one")):
        return Asked.THINGS

    return Asked.COLOR if _names_a_turn(words, code) and awaited.depends_on_a_condition(request, code) else None


def _names_a_turn(words: list[str], code: str) -> bool:
    """Whether the words say that something takes a color: the color comes right after the word for it."""
    turns, colors = _phrases(code, "turns"), _phrases(code, "colors")

    return any(turns.width_at(words, at) and colors.occurs_in(words[at + 1:at + 1 + WORDS_TO_THE_COLOR])
               for at in range(len(words)))


@cache
def _phrases(code: str, role: str) -> PhraseIndex:
    listed = (document(code).get(BLOCK) or {}).get(role) or ()

    return PhraseIndex(tuple(WORD.findall(fold(str(phrase)))) for phrase in listed)
