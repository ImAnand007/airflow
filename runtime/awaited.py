from __future__ import annotations

import re
from functools import cache, lru_cache

from .lang import available, document, fallbacks
from .phrases import PhraseIndex

STAY_ON_WATCH = (
    "Answer at once a question about how things are now, or one whose answer is already shown, such as the hour at "
    "which something happens. But if the command asks to act, or to be told, when something happens and that has not "
    "happened yet, do not answer or reply done: first set up everything that can be set up now, then reply only wait "
    "\"what you wait for\". You stay on watch and get a turn when the screen changes: once it "
    "shows in the elements, the text or the notes, act on it at once, before any other wait."
)
CONDITIONS = "conditions"
TIMES = "times"

_WORD = re.compile(r"[\w']+")


def hint(request: str, language: str) -> str:
    """How to wait for what has not happened yet, when the words hold a condition or a time; else an empty text.

    The planner decides whether there is something to wait for: a question that holds these words is answered.
    """
    return STAY_ON_WATCH if _holds(request, language, (CONDITIONS, TIMES)) else ""


def depends_on_a_condition(request: str, language: str) -> bool:
    """Whether a request holds a condition, which neither a control chosen by its name nor a learned step can check."""
    return _holds(request, language, (CONDITIONS,))


@lru_cache(maxsize=256)
def _holds(request: str, language: str, roles: tuple[str, ...]) -> bool:
    words = _words(request)[:-1]         # one that ends the request has nothing to depend on: it names a control ("si")
    codes = dict.fromkeys((language, *fallbacks()))

    return any(_phrases(code, role).occurs_in(words) for code in codes for role in roles)


@cache
def _phrases(code: str, role: str) -> PhraseIndex:
    listed = (document(code).get("awaited") or {}) if code in available() else {}

    return PhraseIndex(tuple(_words(phrase)) for phrase in listed.get(role) or ())


def _words(text: str) -> list[str]:
    """The words with their accents, which tell a condition of Spanish ("si", "cuando") from a yes or a question."""
    return _WORD.findall(text.casefold().replace("\u2019", "'"))
