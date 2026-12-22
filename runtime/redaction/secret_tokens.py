from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .. import lang as L

TRAILING_PUNCTUATION = ".,;:!?"
PLACEHOLDER = re.compile(r"\{(?:me\.[A-Za-z0-9_]+|secret\.\d+)\}")
MAX_DESCRIPTOR_WORDS = 10


@dataclass(frozen=True)
class Vocabulary:
    terms: dict[str, list[tuple[str, ...]]]
    particles: frozenset[str]
    owners: frozenset[str]
    for_words: frozenset[str]
    breaks: frozenset[str]
    verbs: frozenset[str]
    joiners: frozenset[str]
    nonvalues: frozenset[str]
    entry_verbs: frozenset[str] = frozenset()
    conjunctions: frozenset[str] = frozenset()
    placements: frozenset[str] = frozenset()
    field_words: frozenset[str] = frozenset()
    ambiguous_terms: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Found:
    value: str
    start: int
    end: int
    next_index: int


@dataclass(frozen=True)
class Masking:
    text: str
    tokens: list[re.Match[str]]
    vocabulary: Vocabulary


@dataclass(frozen=True)
class ValueScan:
    index: int
    allow_verb_first: bool = False
    seed: tuple[int, int] | None = None


TermMatch = tuple[int, bool, Found | None]


def is_quoted(token: str) -> bool:
    """Return whether the token is wrapped in matching quotes."""
    return len(token) >= 2 and token[0] in "\"'" and token[-1] == token[0]


def has_placeholder(token: str) -> bool:
    """Return whether the token contains a profile or secret placeholder."""
    return PLACEHOLDER.search(token) is not None


def is_word(token: str, words: frozenset[str]) -> bool:
    """Return whether the token is an unquoted plain word in the vocabulary."""
    word = L.fold(token.rstrip(TRAILING_PUNCTUATION))
    return bool(word) and not is_quoted(token) and not has_placeholder(token) and word in words


def build_found(context: Masking, value: tuple[int, int], next_index: int) -> Found | None:
    """Build the finding for the tokens in the range, or None when they are only quotes or punctuation."""
    start = context.tokens[value[0]].start()
    text = context.text[start:context.tokens[value[1] - 1].end()]
    said = text if is_quoted(text) else text.rstrip(TRAILING_PUNCTUATION)
    offset = 1 if is_quoted(said) else 0
    if len(said) <= 2 * offset:
        return None

    return Found(said[offset:len(said) - offset], start + offset, start + len(said) - offset, next_index)


def split_separator(token: str) -> tuple[str, str] | None:
    """Split the token around its first credential separator."""
    for separator in (":", "="):
        if separator in token:
            head, _, tail = token.partition(separator)
            return head, tail

    return None


def match_term(context: Masking, index: int) -> TermMatch | None:
    """Match the credential term starting at the token index."""
    token = context.tokens[index].group()
    if is_quoted(token) or has_placeholder(token):
        return None
    separator = split_separator(token)
    head = separator[0] if separator is not None else token
    first_word = L.fold(head.rstrip(TRAILING_PUNCTUATION))

    for words in context.vocabulary.terms.get(first_word, ()):
        match = _match_words(context.tokens, index, words)
        if match is not None:
            return match

    return None


def _match_words(tokens: list[re.Match[str]], index: int, words: tuple[str, ...]) -> TermMatch | None:
    end = index + len(words) - 1
    if end >= len(tokens):
        return None
    for offset, expected in enumerate(words[:-1]):
        token = tokens[index + offset].group()
        stripped = token.rstrip(TRAILING_PUNCTUATION)
        if is_quoted(token) or stripped != token or split_separator(token) or L.fold(stripped) != expected:
            return None
    token_match = tokens[end]
    token = token_match.group()
    if is_quoted(token) or has_placeholder(token):
        return None
    separator = split_separator(token)
    head = separator[0] if separator is not None else token
    if L.fold(head.rstrip(TRAILING_PUNCTUATION)) != words[-1]:
        return None
    if separator is None:
        return _separator_token_match(tokens, end + 1) or (end, False, None)
    tail = separator[1].rstrip(TRAILING_PUNCTUATION)
    if not tail:
        return end, True, None
    start = token_match.start() + len(separator[0]) + 1
    return end, True, Found(tail, start, start + len(tail), end + 1)


def _separator_token_match(tokens: list[re.Match[str]], index: int) -> TermMatch | None:
    if index >= len(tokens):
        return None
    token_match = tokens[index]
    token = token_match.group()
    if token in (":", "="):
        return index, True, None
    if token[:1] not in (":", "="):
        return None
    tail = token[1:].rstrip(TRAILING_PUNCTUATION)
    if not tail:
        return index, True, None
    start = token_match.start() + 1
    return index, True, Found(tail, start, start + len(tail), index + 1)


def is_disfluency(token: str) -> bool:
    """Return whether the token is only a hesitation, such as "uh"."""
    if is_quoted(token) or has_placeholder(token):
        return False
    word = L.fold(token.rstrip(TRAILING_PUNCTUATION))

    return bool(word) and word in _fillers()


@lru_cache(maxsize=1)
def _fillers() -> frozenset[str]:
    words: set[str] = set()
    for pack in L.all_packs():
        fast = pack.fast or {}
        for filler in fast.get("fillers") or []:
            folded = L.fold(str(filler)).strip()
            if folded and " " not in folded:
                words.add(folded)

    return frozenset(words)
