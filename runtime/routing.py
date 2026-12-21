from __future__ import annotations

import re
from functools import lru_cache

from .lang import document, fallbacks, fold
from .spoken import (
    Phrases,
    Request,
    Target,
    _filler_index,
    _joiners,
    _open_index,
    _open_verbs,
    _search_verbs,
    _section,
    phrases,
)

__all__ = [
    "Phrases",
    "Request",
    "Target",
    "activity_like",
    "activity_message",
    "phrases",
    "split_open_and_activity",
    "writes_in_a_place",
]


@lru_cache(maxsize=256)
def activity_like(text: str, code: str) -> bool:
    """Whether the words name an open-ended activity rather than one command on one control."""
    languages = (code, *(other for other in fallbacks() if other != code))
    return any(_activity_in(text, other) for other in languages)


@lru_cache(maxsize=256)
def writes_in_a_place(text: str, code: str) -> bool:
    """Whether the words ask to write, paste or put something in a place.

    It is the bounded put request the activity rule already knows: a write verb together with a
    lookup verb or a word naming what was pointed at.
    """
    languages = (code, *(other for other in fallbacks() if other != code))
    return any(_is_bounded_write(phrases(other), _tokens(text)) for other in languages)


def _activity_in(text: str, code: str) -> bool:
    """Whether these words name an open-ended activity in one language."""
    words = _tokens(text)
    spoken = phrases(code)
    if not words or spoken.request(words) is not None:
        return False
    if words[0] in _search_verbs(code) or _is_bounded_write(spoken, words):
        return False
    if _open_verbs(code).intersection(words):
        return _activity_after_opening(text, code)
    return spoken.activity.occurs_in(words)


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(fold(word) for word in re.findall(r"\w+", text))


def _is_bounded_write(spoken: Phrases, words: tuple[str, ...]) -> bool:
    """Whether a request looks one thing up and puts it somewhere, or writes one thing a
    pronoun or pointing word names: a bounded task, never an open-ended activity."""
    if not spoken.activity_puts.intersection(words):
        return False
    return bool(spoken.activity_lookups.intersection(words)
                or spoken.activity_references.intersection(words))


def _activity_after_opening(text: str, code: str) -> bool:
    """Whether the clause that follows an opening in this request names an activity, so that the
    request opens something and then plays, draws or makes in it."""
    spoken = phrases(code)
    for opening, activity in _split_after_joiners(text, code):
        if _opens_something(opening, code) and _names_an_activity(spoken, activity):
            return True

    return False


def _names_an_activity(spoken: Phrases, clause: str) -> bool:
    """Whether this clause is an activity of its own: it names one, or acts on something new.

    A clause whose activity verb acts on a pronoun or a pointing word is a command on what was
    just opened ("open the song and play it"), not an activity that starts in it.
    """
    words = _tokens(clause)
    if not words:
        return False
    if spoken.activity_nouns.occurs_in(words):
        return True
    if not spoken.activity_verbs.occurs_in(words):
        return False

    return not spoken.activity_references.intersection(words)


def activity_message(code: str) -> str:
    """What to tell the user when an open-ended activity needs the planner and it is off."""
    section = document(code).get("activity") or {}
    return str(section.get("needs_planner") or "") if isinstance(section, dict) else ""


def split_open_and_activity(text: str, code: str) -> tuple[str, str] | None:
    """Split a request that opens something and then starts an activity in it.

    Args:
        text: The whole request as it was spoken.
        code: The language of the request.

    Returns:
        The opening request and the activity that follows it, or None when the request is not a
        plain open joined to an activity verb of the language.
    """
    for opening, activity in _split_after_joiners(text, code):
        if _opens_something(opening, code) and _carries_activity_verb(activity, code) \
                and activity_like(activity, code):
            return _tidy(opening), _tidy(activity)

    return None


def _split_after_joiners(text: str, code: str) -> list[tuple[str, str]]:
    """Every (opening, activity) pair a conjunction or a pause in the request allows."""
    tokens = list(re.finditer(r"\w+", text))
    folded = [fold(token.group(0)) for token in tokens]
    joiners = _joiners(code)
    splits: list[tuple[str, str]] = []
    index = 0
    while index < len(folded):
        width = joiners.width_at(folded, index) if index else 0
        if width and index + width < len(folded):
            splits.append((text[:tokens[index].start()], text[tokens[index + width - 1].end():]))
            index += width
            continue
        if index and _has_pause(text, tokens[index - 1].end(), tokens[index].start()):
            splits.append((text[:tokens[index - 1].end()], text[tokens[index].start():]))
        index += 1

    return splits


def _opens_something(opening: str, code: str) -> bool:
    """Whether these words are one plain request to open something, with nothing else."""
    words = _tokens(opening)
    start = _skip_fillers(words, code)
    width = _open_index(code).width_at(words, start)
    return bool(width) and start + width < len(words) and not _joiners(code).occurs_in(words)


def _skip_fillers(words: tuple[str, ...], code: str) -> int:
    fillers = _filler_index(code)
    position = 0
    while (width := fillers.width_at(words, position)):
        position += width

    return position


def _carries_activity_verb(text: str, code: str) -> bool:
    """Whether these words carry one of the language's activity verbs."""
    words = _tokens(text)
    return bool(words) and phrases(code).activity_verbs.occurs_in(words)


def _has_pause(text: str, start: int, end: int) -> bool:
    return bool(re.search(r"[.,;!?]", text[start:end]))


def _tidy(text: str) -> str:
    return text.strip(" ,.;:¿¡")
