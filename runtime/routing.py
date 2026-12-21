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

    It is the bounded put request the activity rule already knows: a lookup the request starts
    with and a write verb, or a write verb acting on what a pronoun or pointing word names.
    """
    languages = (code, *(other for other in fallbacks() if other != code))
    return any(_is_bounded_write(text, other) for other in languages)


def _activity_in(text: str, code: str) -> bool:
    """Whether these words name an open-ended activity in one language."""
    words = _tokens(text)
    spoken = phrases(code)
    if not words or spoken.request(words) is not None:
        return False
    if words[0] in _search_verbs(code) or _is_bounded_write(text, code):
        return False
    if _open_verbs(code).intersection(words):
        return _activity_after_opening(text, code)
    return spoken.activity.occurs_in(words)


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(fold(word) for word in re.findall(r"\w+", text))


def _is_bounded_write(text: str, code: str) -> bool:
    """Whether a request looks one thing up and then puts it somewhere, or writes one thing a
    pronoun or pointing word names: a bounded task, never an open-ended activity.

    The lookup has to be what the request starts with. A request that starts with an activity
    and then saves or copies something ("draw a house and save a copy") is that activity, and a
    word the lookup list shares with a noun is read as a lookup only in that leading place.
    """
    words = _tokens(text)
    spoken = phrases(code)
    clauses = [text, *(clause for _, clause in _split_after_joiners(text, code))]
    if not any(_starts_with_put(clause, code, spoken.activity_puts) for clause in clauses):
        return False
    if spoken.activity_references.intersection(words):
        return True

    start = _skip_fillers(words, code)

    return start < len(words) and words[start] in spoken.activity_lookups


def _starts_with_put(text: str, code: str, puts: frozenset[str]) -> bool:
    words = _tokens(text)
    start = _skip_fillers(words, code)

    return start < len(words) and words[start] in puts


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

    A clause that looks something up is the command the opening asked for ("open the reader and
    search for a poem"), and a clause whose activity verb acts on a pronoun or a pointing word is
    a command on what was just opened ("open the song and play it"), not an activity in it.
    """
    words = _tokens(clause)
    if not words or words[0] in spoken.activity_lookups:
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
    """Whether these two words are separated by a pause, never by a mark inside a name.

    A dot between two letters belongs to a host name or a file name ("example.poem.com"), so it
    is not a clause boundary; a mark next to a space or at the edge of the request is one.
    """
    for mark in re.finditer(r"[.,;!?]", text[start:end]):
        index = start + mark.start()
        before = text[index - 1] if index else ""
        after = text[index + 1] if index + 1 < len(text) else ""
        if not (before.isalnum() and after.isalnum()):
            return True

    return False


def _tidy(text: str) -> str:
    return text.strip(" ,.;:¿¡")
