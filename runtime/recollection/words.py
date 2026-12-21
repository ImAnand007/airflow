from __future__ import annotations

import re

from ..lang import WORD_PATTERN, fold

Phrase = tuple[str, ...]

_TOKEN = re.compile(WORD_PATTERN)
_APOSTROPHE = re.compile(r"(?<=\w)['’](?=\w)")
_QUOTES = frozenset("\"'`“”‘’«»„")
_BREAKS = frozenset(",;\n\r")


def words(text: str) -> Phrase:
    """Folded word tokens of an utterance, with inner apostrophes removed."""
    folded = _APOSTROPHE.sub("", fold(text))

    return tuple(_TOKEN.findall(folded))


def has_quotes(text: str) -> bool:
    """Whether the utterance carries a quote, so content can hide a command."""
    folded = _APOSTROPHE.sub("", fold(text))

    return any(character in _QUOTES for character in folded)


def has_break(text: str) -> bool:
    """Whether sentence punctuation splits the utterance into several commands."""
    return any(character in _BREAKS for character in fold(text))


def starts_with(tokens: Phrase, phrase: Phrase) -> bool:
    """Whether the tokens begin with the whole phrase."""
    return len(tokens) >= len(phrase) and tokens[:len(phrase)] == phrase


def occurs_in(tokens: Phrase, phrase: Phrase) -> bool:
    """Whether the phrase appears as contiguous tokens anywhere."""
    if not phrase or len(phrase) > len(tokens):
        return False

    return any(tokens[start:start + len(phrase)] == phrase
               for start in range(len(tokens) - len(phrase) + 1))


def is_partial_of(tokens: Phrase, phrase: Phrase) -> bool:
    """Whether the tokens are an incomplete spoken prefix of the phrase."""
    if not tokens or len(tokens) > len(phrase):
        return False
    if tokens[:-1] != phrase[:len(tokens) - 1]:
        return False

    return phrase[len(tokens) - 1].startswith(tokens[-1])


def matching_start(tokens: Phrase, phrases: tuple[Phrase, ...]) -> tuple[Phrase, int] | None:
    """The longest phrase that begins the tokens, with its length in tokens."""
    for phrase in phrases:
        if starts_with(tokens, phrase):
            return phrase, len(phrase)

    return None


def matching_end(tokens: Phrase, phrases: tuple[Phrase, ...]) -> tuple[Phrase, int] | None:
    """The longest phrase that ends the tokens, with its length in tokens."""
    for phrase in phrases:
        width = len(phrase)
        if width < len(tokens) and tokens[-width:] == phrase:
            return phrase, width

    return None


def strip_leading(tokens: Phrase, phrases: tuple[Phrase, ...]) -> Phrase:
    """Drop every leading filler phrase from the tokens."""
    remaining = tokens
    while (matched := matching_start(remaining, phrases)) is not None:
        remaining = remaining[matched[1]:]

    return remaining
