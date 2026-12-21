from __future__ import annotations

import re
import unicodedata

_WORD = re.compile(r"\w+", re.UNICODE)
_MINIMUM_PREFIX = 4
_MINIMUM_ASCII_TOKEN = 2


def words(text: str) -> tuple[str, ...]:
    """Normalized words of a label or command, in order, without accents or case."""
    normalized: list[str] = []
    for raw in _WORD.findall(text or ""):
        decomposed = unicodedata.normalize("NFKD", raw.casefold())
        cleaned = "".join(character for character in decomposed if not unicodedata.combining(character))
        if cleaned:
            normalized.append(cleaned)
    return tuple(normalized)


def command_words(transcript: str) -> tuple[str, ...]:
    """Distinct command words worth matching against screen labels."""
    seen: dict[str, None] = {}
    for token in words(transcript):
        if len(token) >= _MINIMUM_ASCII_TOKEN or not token.isascii():
            seen.setdefault(token, None)
    return tuple(seen)


def word_overlap(command_word: str, label_word: str) -> float:
    """How strongly one command word matches one label word, from 0 to 1."""
    if command_word == label_word:
        return 1.0
    if min(len(command_word), len(label_word)) < _MINIMUM_PREFIX:
        return 0.0

    common = 0
    for left, right in zip(command_word, label_word):
        if left != right:
            break
        common += 1
    if common < _MINIMUM_PREFIX:
        return 0.0
    return round(common / max(len(command_word), len(label_word)), 4)


def label_score(label: str, commands: tuple[str, ...], cache: dict[str, float]) -> float:
    """Total command overlap of one screen label, cached for repeated labels."""
    if not commands:
        return 0.0
    if label in cache:
        return cache[label]

    label_words = words(label)
    score = sum(max((word_overlap(command, word) for word in label_words), default=0.0) for command in commands)
    cache[label] = score
    return score
