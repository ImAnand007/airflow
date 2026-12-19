from __future__ import annotations

import re
from dataclasses import dataclass

from . import lang as L

TRAILING_PUNCTUATION = ".,;:!?"
TOKEN = re.compile(r'"[^"]*"|\'[^\']*\'|\S+')
PLACEHOLDER = re.compile(r"\{(?:me\.[A-Za-z0-9_]+|secret\.\d+)\}")
MAX_DESCRIPTOR_WORDS = 4


@dataclass(frozen=True)
class Vocabulary:
    terms: tuple[tuple[str, ...], ...]
    particles: frozenset[str]
    owners: frozenset[str]
    for_words: frozenset[str]
    breaks: frozenset[str]
    verbs: frozenset[str]
    joiners: frozenset[str]
    nonvalues: frozenset[str]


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


def find_value(context: Masking, index: int, floor: int = 0) -> Found | None:
    """Find a secret value announced by the credential term at the token index."""
    term = _match_term(context, index)
    if term is None:
        return None
    end, has_separator, inline = term
    if has_separator and inline is not None:
        return _collect_inline(context, end, inline)
    if has_separator:
        return _collect_after(context, end + 1, allow_verb_first=True)

    particle_end = _particle_end(context, end + 1)
    if particle_end is not None:
        found = _collect_after(context, particle_end, allow_verb_first=True)
        candidate_start = particle_end
    elif _has_reverse_prefix(context, index) and _starts_reverse_value(
        context, _skip_joiners(context, end + 1)
    ):
        found = None
        candidate_start = end + 1
    else:
        found = _collect_after(context, end + 1, allow_verb_first=False)
        candidate_start = end + 1

    if found is not None or _starts_with_placeholder(context, candidate_start):
        return found
    if not _has_reverse_prefix(context, index):
        return None
    return _collect_before(context, index - 3, end + 1, floor)


def _match_term(context: Masking, index: int) -> TermMatch | None:
    token = context.tokens[index].group()
    if _is_quoted(token) or _has_placeholder(token):
        return None
    for words in context.vocabulary.terms:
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
        if _is_quoted(token) or stripped != token or _split_separator(token) or L.fold(stripped) != expected:
            return None
    token_match = tokens[end]
    token = token_match.group()
    if _is_quoted(token) or _has_placeholder(token):
        return None
    separator = _split_separator(token)
    head = separator[0] if separator is not None else token
    if L.fold(head.rstrip(TRAILING_PUNCTUATION)) != words[-1]:
        return None
    if separator is None:
        return end, False, None
    tail = separator[1].rstrip(TRAILING_PUNCTUATION)
    if not tail:
        return end, True, None
    start = token_match.start() + len(separator[0]) + 1
    return end, True, Found(tail, start, start + len(tail), end + 1)


def _particle_end(context: Masking, start: int) -> int | None:
    vocabulary = context.vocabulary
    if start >= len(context.tokens):
        return None
    token = context.tokens[start].group()
    if _is_word(token, vocabulary.particles):
        return start + 1
    if not _is_word(token, vocabulary.for_words):
        return None
    for offset in range(MAX_DESCRIPTOR_WORDS):
        index = start + 1 + offset
        if index >= len(context.tokens):
            return None
        descriptor = context.tokens[index].group()
        stripped = descriptor.rstrip(TRAILING_PUNCTUATION)
        word = L.fold(stripped)
        if _is_quoted(descriptor) or _has_placeholder(descriptor) or not word or stripped != descriptor:
            return None
        if word in vocabulary.particles:
            return index + 1
        if word in vocabulary.breaks or word in vocabulary.verbs:
            return None
    return None


def _collect_inline(context: Masking, end: int, inline: Found) -> Found | None:
    if inline.end < context.tokens[end].end():
        return inline
    scan = ValueScan(end + 1, seed=(inline.start, inline.end))
    return _collect_words_after(context, scan) or inline


def _collect_after(context: Masking, start: int, allow_verb_first: bool) -> Found | None:
    index = _skip_joiners(context, start)
    if index >= len(context.tokens):
        joiners = [match for match in context.tokens[start:index]
                   if allow_verb_first and _is_word(match.group(), context.vocabulary.joiners)]
        if not joiners:
            return None
        value = context.text[joiners[0].start():joiners[-1].end()]
        return Found(value, joiners[0].start(), joiners[-1].end(), index)
    if not allow_verb_first and _is_nonvalue(context, context.tokens[index].group()):
        return None
    token_match = context.tokens[index]
    token = token_match.group()
    if _is_quoted(token):
        inner = token[1:-1]
        return None if not inner or _has_placeholder(inner) else Found(
            inner, token_match.start(), token_match.end(), index + 1
        )
    if _has_placeholder(token):
        return None
    scan = ValueScan(index, allow_verb_first=allow_verb_first)
    return _collect_words_after(context, scan)


def _skip_joiners(context: Masking, start: int) -> int:
    index = start
    while index < len(context.tokens):
        token = context.tokens[index].group()
        if _is_quoted(token) and not token[1:-1]:
            index += 1
            continue
        if _has_placeholder(token) or token.rstrip(TRAILING_PUNCTUATION) != token:
            break
        if not _is_word(token, context.vocabulary.joiners):
            break
        index += 1
    return index


def _collect_words_after(context: Masking, scan: ValueScan) -> Found | None:
    spans: list[tuple[int, int]] = [] if scan.seed is None else [scan.seed]
    index = scan.index
    while index < len(context.tokens):
        token = context.tokens[index].group()
        stripped = token.rstrip(TRAILING_PUNCTUATION)
        word = L.fold(stripped)
        if not word or _is_quoted(token) or _has_placeholder(token) or word in context.vocabulary.breaks:
            break
        if word in context.vocabulary.verbs and not (scan.allow_verb_first and not spans):
            break
        if spans and (_starts_announcement(context, index) or _starts_announcement(context, index, owned=True)):
            break
        if spans and _starts_reverse_value(context, index):
            break
        spans.append((context.tokens[index].start(), context.tokens[index].start() + len(stripped)))
        index += 1
        if stripped != token:
            break
    if not spans:
        return None
    return Found(context.text[spans[0][0]:spans[-1][1]], spans[0][0], spans[-1][1], index)


def _starts_announcement(context: Masking, index: int, owned: bool = False) -> bool:
    token = context.tokens[index].group()
    if owned:
        if not _is_word(token, context.vocabulary.owners) or index + 1 >= len(context.tokens):
            return False
        index += 1
    term = _match_term(context, index)
    if term is None:
        return False
    end, has_separator, _ = term
    return has_separator or _particle_end(context, end + 1) is not None


def _has_reverse_prefix(context: Masking, index: int) -> bool:
    tokens = context.tokens
    if index < 2 or not _is_word(tokens[index - 1].group(), context.vocabulary.owners):
        return False
    return _is_word(tokens[index - 2].group(), context.vocabulary.particles)


def _starts_with_placeholder(context: Masking, start: int) -> bool:
    index = _skip_joiners(context, start)
    return index < len(context.tokens) and _has_placeholder(context.tokens[index].group())


def _starts_reverse_value(context: Masking, index: int) -> bool:
    tokens = context.tokens
    if index + 3 >= len(tokens):
        return False
    particle = _is_word(tokens[index + 1].group(), context.vocabulary.particles)
    owner = _is_word(tokens[index + 2].group(), context.vocabulary.owners)
    return particle and owner and _match_term(context, index + 3) is not None


def _collect_before(context: Masking, start: int, next_index: int, floor: int) -> Found | None:
    if start < 0 or context.tokens[start].start() < floor:
        return None
    token = context.tokens[start].group()
    if _is_quoted(token):
        inner = token[1:-1]
        return None if not inner or _has_placeholder(inner) else Found(
            inner, context.tokens[start].start(), context.tokens[start].end(), next_index
        )
    spans: list[tuple[int, int]] = []
    for index in range(start, -1, -1):
        token_match = context.tokens[index]
        if token_match.start() < floor or (index < start and _match_term(context, index) is not None):
            break
        token = token_match.group()
        stripped = token.rstrip(TRAILING_PUNCTUATION)
        word = L.fold(stripped)
        invalid = _is_quoted(token) or _has_placeholder(token) or not word or stripped != token
        if invalid or word in context.vocabulary.breaks:
            break
        if word in context.vocabulary.verbs:
            return None
        spans.append((token_match.start(), token_match.end()))
    if not spans:
        return None
    return Found(context.text[spans[-1][0]:spans[0][1]], spans[-1][0], spans[0][1], next_index)


def _is_quoted(token: str) -> bool:
    return len(token) >= 2 and token[0] in "\"'" and token[-1] == token[0]


def _has_placeholder(token: str) -> bool:
    return PLACEHOLDER.search(token) is not None


def _is_word(token: str, words: frozenset[str]) -> bool:
    word = L.fold(token.rstrip(TRAILING_PUNCTUATION))
    return bool(word) and not _is_quoted(token) and not _has_placeholder(token) and word in words


def _is_nonvalue(context: Masking, token: str) -> bool:
    vocabulary = context.vocabulary
    return any(_is_word(token, words) for words in (vocabulary.nonvalues, vocabulary.particles, vocabulary.for_words))


def _split_separator(token: str) -> tuple[str, str] | None:
    for separator in (":", "="):
        if separator in token:
            head, _, tail = token.partition(separator)
            return head, tail
    return None
