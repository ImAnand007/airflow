from __future__ import annotations

import re
from functools import lru_cache

from .. import lang as L
from .secret_tokens import (
    PLACEHOLDER,
    TRAILING_PUNCTUATION,
    Found,
    Masking,
    TermMatch,
    Vocabulary,
    has_placeholder,
    is_quoted,
    is_word,
    match_term,
)

MAX_REVERSE_MODIFIERS = 3
MAX_REVERSE_LOOKBACK = 5

__all__ = [
    "MAX_REVERSE_LOOKBACK",
    "MAX_REVERSE_MODIFIERS",
    "PLACEHOLDER",
    "TRAILING_PUNCTUATION",
    "Found",
    "Masking",
    "TermMatch",
    "Vocabulary",
    "collect_reverse_value",
    "has_placeholder",
    "is_quoted",
    "is_word",
    "match_term",
    "reverse_value_index",
    "starts_reverse_announcement",
]


def reverse_value_index(context: Masking, term_index: int) -> int | None:
    """Return the value token index before a reverse announcement ending at the term."""
    owner_index = _reverse_owner_index(context, term_index)
    if owner_index is None or owner_index < 2:
        return None
    if not is_word(context.tokens[owner_index - 1].group(), context.vocabulary.particles):
        return None

    return owner_index - 2


def _reverse_owner_index(context: Masking, term_index: int) -> int | None:
    cursor = term_index - 1
    for _ in range(MAX_REVERSE_MODIFIERS + 1):
        if cursor < 1:
            return None
        if is_word(context.tokens[cursor].group(), context.vocabulary.owners):
            return cursor
        if not _is_neutral_modifier(context, cursor):
            return None
        cursor -= 1

    return None


def _is_neutral_modifier(context: Masking, index: int) -> bool:
    token_match = context.tokens[index]
    token = token_match.group()
    if is_quoted(token) or has_placeholder(token):
        return False
    stripped = token.rstrip(TRAILING_PUNCTUATION)
    if not stripped or stripped != token or match_term(context, index) is not None:
        return False
    word = L.fold(stripped)
    vocabulary = context.vocabulary
    blocked = (vocabulary.breaks, vocabulary.verbs, vocabulary.particles,
               vocabulary.owners, vocabulary.for_words, vocabulary.nonvalues)

    return not any(word in words for words in blocked)


def starts_reverse_announcement(context: Masking, index: int) -> bool:
    """Return whether a reverse announcement starts at the value token index."""
    tokens = context.tokens
    particle_index = index + 1
    if particle_index + 1 >= len(tokens):
        return False
    if not is_word(tokens[particle_index].group(), context.vocabulary.particles):
        return False
    if not is_word(tokens[particle_index + 1].group(), context.vocabulary.owners):
        return False
    cursor = particle_index + 2
    for _ in range(MAX_REVERSE_MODIFIERS + 1):
        if cursor >= len(tokens) or match_term(context, cursor) is not None:
            return cursor < len(tokens)
        if not _is_neutral_modifier(context, cursor):
            return False
        cursor += 1

    return False


def collect_reverse_value(context: Masking, start: int, next_index: int, floor: int) -> Found | None:
    """Collect the value spoken before a reverse announcement."""
    tokens = context.tokens
    if start < 0 or start >= len(tokens) or tokens[start].start() < floor:
        return None
    quoted = _reverse_quoted_value(tokens[start], next_index)
    if quoted is not None:
        return quoted
    spans: list[tuple[int, int]] = []
    for index in range(start, -1, -1):
        if not _append_reverse_token(context, index, start, floor, spans):
            break
    if not spans:
        return None

    return Found(context.text[spans[-1][0]:spans[0][1]], spans[-1][0], spans[0][1], next_index)


def _reverse_quoted_value(token_match: re.Match[str], next_index: int) -> Found | None:
    token = token_match.group().rstrip(TRAILING_PUNCTUATION)
    if not is_quoted(token):
        return None
    inner = token[1:-1]
    if not inner or has_placeholder(inner):
        return None
    end = token_match.start() + len(token)

    return Found(inner, token_match.start(), end, next_index)


def _append_reverse_token(
    context: Masking, index: int, start: int, floor: int, spans: list[tuple[int, int]]
) -> bool:
    token_match = context.tokens[index]
    if token_match.start() < floor:
        return False
    if index < start and match_term(context, index) is not None:
        return False
    token = token_match.group()
    stripped = token.rstrip(TRAILING_PUNCTUATION)
    if index < start and stripped != token:
        return False
    if is_quoted(token) or has_placeholder(token):
        return False
    word = L.fold(stripped)
    if not word:
        return False
    if word in context.vocabulary.breaks or word in context.vocabulary.verbs:
        return _append_guarded(context, index, start, floor, spans, word)

    spans.append((token_match.start(), token_match.start() + len(stripped)))

    return True


def _append_guarded(
    context: Masking, index: int, start: int, floor: int, spans: list[tuple[int, int]], word: str
) -> bool:
    if word in context.vocabulary.breaks:
        allowed = bool(spans) and _can_cross_conjunction(context, index, floor)
    else:
        allowed = _can_include_verb(context, index, floor)
    if not allowed:
        return False
    token_match = context.tokens[index]
    stripped = token_match.group().rstrip(TRAILING_PUNCTUATION)
    spans.append((token_match.start(), token_match.start() + len(stripped)))

    return True


def _can_include_verb(context: Masking, index: int, floor: int) -> bool:
    previous = index - 1
    if previous < 0 or context.tokens[previous].start() < floor:
        return True

    return _is_plain_value(context, previous, floor)


def _is_plain_value(context: Masking, index: int, floor: int) -> bool:
    token_match = context.tokens[index]
    if token_match.start() < floor:
        return False
    token = token_match.group()
    stripped = token.rstrip(TRAILING_PUNCTUATION)
    if not stripped or stripped != token or is_quoted(token) or has_placeholder(token):
        return False
    if match_term(context, index) is not None:
        return False
    word = L.fold(stripped)

    return word not in context.vocabulary.breaks and word not in context.vocabulary.verbs


def _can_cross_conjunction(context: Masking, index: int, floor: int) -> bool:
    conjunctions = _conjunctions()
    if L.fold(context.tokens[index].group().rstrip(TRAILING_PUNCTUATION)) not in conjunctions:
        return False
    cursor = index - 1
    checked = 0
    has_value = False
    while cursor >= 0 and checked < MAX_REVERSE_LOOKBACK:
        token_match = context.tokens[cursor]
        if token_match.start() < floor:
            break
        token = token_match.group()
        stripped = token.rstrip(TRAILING_PUNCTUATION)
        if stripped != token or is_quoted(token) or has_placeholder(token) or not stripped:
            return False
        word = L.fold(stripped)
        if match_term(context, cursor) is not None or word in context.vocabulary.verbs:
            return False
        if word in context.vocabulary.breaks and word not in conjunctions:
            return False
        has_value = has_value or word not in context.vocabulary.breaks
        cursor -= 1
        checked += 1

    return has_value


@lru_cache(maxsize=None)
def _conjunctions() -> frozenset[str]:
    words: set[str] = set()
    for code in L.available():
        fast = L.load(code).fast or {}
        for phrase in fast.get("conjunctions") or []:
            parts = tuple(L.fold(str(phrase)).split())
            if len(parts) == 1:
                words.add(parts[0])

    return frozenset(words)
