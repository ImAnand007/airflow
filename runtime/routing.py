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
]


@lru_cache(maxsize=256)
def activity_like(text: str, code: str) -> bool:
    """Whether the words name an open-ended activity rather than one command on one control."""
    languages = (code, *(other for other in fallbacks() if other != code))
    return any(_activity_in(text, other) for other in languages)


def _activity_in(text: str, code: str) -> bool:
    """Whether these words name an open-ended activity in one language."""
    words = tuple(fold(word) for word in re.findall(r"\w+", text))
    spoken = phrases(code)
    if not words or spoken.request(words) is not None:
        return False
    if _open_verbs(code).intersection(words) or words[0] in _search_verbs(code):
        return False
    return spoken.activity.occurs_in(words)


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
    words = tuple(fold(word) for word in re.findall(r"\w+", opening))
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
    words = tuple(fold(word) for word in re.findall(r"\w+", text))
    return bool(words) and phrases(code).activity_verbs.occurs_in(words)


def _has_pause(text: str, start: int, end: int) -> bool:
    return bool(re.search(r"[.,;!?]", text[start:end]))


def _tidy(text: str) -> str:
    return text.strip(" ,.;:¿¡")
