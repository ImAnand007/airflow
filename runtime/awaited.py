from __future__ import annotations

import re
from functools import cache, lru_cache

from .lang import available, document, fallbacks
from .phrases import PhraseIndex

STAY_ON_WATCH = (
    "Answer at once a question about how things are now, or one whose answer is already shown, such as the hour at "
    "which something happens. But if the command asks to act, or to be told, when something happens and that has "
    "not happened yet, do not answer or reply done: first set up everything that can be set up now, then reply only"
    " wait \"what you wait for\". You stay on watch and get a turn when the screen changes: once it shows in the "
    "elements, the text or the notes, act on it at once, before any other wait. If one action is all that it will "
    "take, write instead wait words \"parcel\" \"Ana\" \"delivered\" and under it that action, by kind and name if "
    "its control is not there yet: it runs the moment one new text has all the words, long before you could answer."
    " Give the words of the request that tell the event from a similar one: what happens, to what, and always who "
    "it is for or by. A text that lacks one only gives you a turn. wait gone \"loading\" and wait enabled \"button "
    "name\" work alike. Only when the picture already shows the very thing that will change, such as a light that "
    "is off or a door that is shut, reply instead wait #N x y with its point and, under it, the line to run: it "
    "runs the moment that point changes. Never guess the point."
)
CONDITIONS = "conditions"
COURTESY = "courtesy"
DEADLINES = "deadlines"
TIMES = "times"

_WORD = re.compile(r"[\w']+")
_HOUR = re.compile(r"\b\d{1,2}:\d{2}\b")


def hint(request: str, language: str) -> str:
    """How to wait for what has not happened yet, when the words hold a condition or a time; else an empty text.

    The planner decides whether there is something to wait for: a question that holds these words is answered.
    """
    return STAY_ON_WATCH if _holds(request, language, (CONDITIONS, TIMES)) else ""


def is_live(request: str, language: str) -> bool:
    """Whether a request has to act in time: on what has not happened yet, or before an hour it names.

    What is said out of politeness ("if you can") sets no condition.
    """
    if _HOUR.search(request) and _holds(request, language, (DEADLINES,)):
        return True

    return _holds(_without_courtesy(request, language), language, (CONDITIONS, TIMES))


def depends_on_a_condition(request: str, language: str) -> bool:
    """Whether a request holds a condition, which neither a control chosen by its name nor a learned step can check."""
    return _holds(request, language, (CONDITIONS,))


@lru_cache(maxsize=256)
def _holds(request: str, language: str, roles: tuple[str, ...]) -> bool:
    words, codes = _words(request), dict.fromkeys((language, *fallbacks()))

    return any(_is_said(_phrases(code, role), words) for code in codes for role in roles)


def _is_said(phrases: PhraseIndex, words: list[str]) -> bool:
    """Whether one is said. A single word that ends the request has nothing to depend on: it names a control ("si")."""
    return phrases.occurs_in(words[:-1]) or any(phrases.width_at(words, at) > 1 for at in range(len(words)))


def _without_courtesy(request: str, language: str) -> str:
    words, position, kept = _words(request), 0, []
    polite = [_phrases(code, COURTESY) for code in dict.fromkeys((language, *fallbacks()))]
    while position < len(words):
        width = max(phrases.width_at(words, position) for phrases in polite)
        kept += [] if width else [words[position]]
        position += width or 1

    return " ".join(kept)


@cache
def _phrases(code: str, role: str) -> PhraseIndex:
    listed = (document(code).get("awaited") or {}) if code in available() else {}

    return PhraseIndex(tuple(_words(phrase)) for phrase in listed.get(role) or ())


def _words(text: str) -> list[str]:
    """The words with their accents, which tell a condition of Spanish ("si", "cuando") from a yes or a question."""
    return _WORD.findall(text.casefold().replace("\u2019", "'"))
