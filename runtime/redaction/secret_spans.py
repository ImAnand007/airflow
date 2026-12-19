from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from .. import lang as L
from .secret_reverse import (
    collect_reverse_value,
    reverse_value_index,
    starts_reverse_announcement,
)
from .secret_tokens import (
    MAX_DESCRIPTOR_WORDS,
    TRAILING_PUNCTUATION,
    Found,
    Masking,
    ValueScan,
    Vocabulary,
    has_placeholder,
    is_quoted,
    is_word,
    match_term,
    split_separator,
)

TOKEN = re.compile(r'"[^"]*"|\'[^\']*\'|\S+')


def find_value(context: Masking, index: int, floor: int = 0) -> Found | None:
    """Find a secret value announced by the credential term at the token index."""
    term = match_term(context, index)
    if term is None:
        return None
    end, has_separator, inline = term
    if has_separator and inline is not None:
        return _collect_inline(context, end, inline)
    if has_separator:
        return _collect_after(context, end + 1, allow_verb_first=True)

    reverse_start = reverse_value_index(context, index)
    particle_end = _particle_end(context, end + 1)
    if particle_end is not None:
        found = _collect_after(context, particle_end, allow_verb_first=True)
        candidate_start = particle_end
    elif reverse_start is not None and starts_reverse_announcement(
        context, _skip_joiners(context, end + 1)
    ):
        found = None
        candidate_start = end + 1
    else:
        found = _collect_after(context, end + 1, allow_verb_first=False)
        candidate_start = end + 1

    if found is not None or _starts_with_placeholder(context, candidate_start):
        return found
    if reverse_start is None:
        return None

    return collect_reverse_value(context, reverse_start, end + 1, floor)


def _particle_end(context: Masking, start: int) -> int | None:
    vocabulary = context.vocabulary
    if start >= len(context.tokens):
        return None
    token = context.tokens[start].group()
    if is_word(token, vocabulary.particles):
        return start + 1
    if not is_word(token, vocabulary.for_words):
        return None
    for offset in range(MAX_DESCRIPTOR_WORDS):
        index = start + 1 + offset
        if index >= len(context.tokens):
            return None
        descriptor = context.tokens[index].group()
        if descriptor in (":", "="):
            return index + 1
        separator = split_separator(descriptor)
        if separator is not None:
            head, tail = separator
            if tail.rstrip(TRAILING_PUNCTUATION) or not _is_descriptor_word(head, vocabulary):
                return None
            return index + 1
        stripped = descriptor.rstrip(TRAILING_PUNCTUATION)
        word = L.fold(stripped)
        if is_quoted(descriptor) or has_placeholder(descriptor) or not word or stripped != descriptor:
            return None
        if word in vocabulary.particles:
            return index + 1
        if word in vocabulary.breaks:
            return None

    return None


def _is_descriptor_word(token: str, vocabulary: Vocabulary) -> bool:
    stripped = token.rstrip(TRAILING_PUNCTUATION)
    word = L.fold(stripped)

    return bool(word) and stripped == token and word not in vocabulary.breaks


def _collect_inline(context: Masking, end: int, inline: Found) -> Found | None:
    if inline.end < context.tokens[end].end():
        return inline
    scan = ValueScan(end + 1, seed=(inline.start, inline.end))

    return _collect_words_after(context, scan) or inline


def _collect_after(context: Masking, start: int, allow_verb_first: bool) -> Found | None:
    index = _skip_joiners(context, start)
    if index >= len(context.tokens):
        joiners = [match for match in context.tokens[start:index]
                   if allow_verb_first and is_word(match.group(), context.vocabulary.joiners)]
        if not joiners:
            return None
        value = context.text[joiners[0].start():joiners[-1].end()]

        return Found(value, joiners[0].start(), joiners[-1].end(), index)
    if not allow_verb_first and _is_nonvalue(context, context.tokens[index].group()):
        return None
    token_match = context.tokens[index]
    token = token_match.group()
    if is_quoted(token):
        inner = token[1:-1]
        return None if not inner or has_placeholder(inner) else Found(
            inner, token_match.start(), token_match.end(), index + 1
        )
    if has_placeholder(token):
        return None
    scan = ValueScan(index, allow_verb_first=allow_verb_first)

    return _collect_words_after(context, scan)


def _skip_joiners(context: Masking, start: int) -> int:
    index = start
    while index < len(context.tokens):
        token = context.tokens[index].group()
        if is_quoted(token) and not token[1:-1]:
            index += 1
            continue
        if has_placeholder(token) or token.rstrip(TRAILING_PUNCTUATION) != token:
            break
        if not is_word(token, context.vocabulary.joiners):
            break
        index += 1

    return index


@dataclass
class _Draft:
    parts: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    leading_start: int | None = None
    leading_end: int = 0
    start: int | None = None
    end: int = 0


def _collect_words_after(context: Masking, scan: ValueScan) -> Found | None:
    draft = _start_draft(context, scan)
    index = scan.index
    while index < len(context.tokens):
        token_match = context.tokens[index]
        token = token_match.group()
        if _is_disfluency(token):
            _add_disfluency(draft, token_match, token)
            index += 1
            continue
        stripped = token.rstrip(TRAILING_PUNCTUATION)
        if not stripped:
            _include_leading(draft, token_match.start())
            index += 1
            continue
        if _breaks_value(context, index, token, stripped, draft.parts, scan.allow_verb_first):
            break
        _add_word(draft, token_match, stripped)
        index += 1

    return _finish_draft(draft, index)


def _start_draft(context: Masking, scan: ValueScan) -> _Draft:
    if scan.seed is None:
        return _Draft()
    start, end = scan.seed

    return _Draft(parts=[context.text[start:end]], start=start, end=end)


def _add_disfluency(draft: _Draft, token_match: re.Match[str], token: str) -> None:
    if draft.parts:
        return
    stripped = token.rstrip(TRAILING_PUNCTUATION)
    _include_leading(draft, token_match.start())
    draft.leading_end = token_match.start() + len(stripped)
    draft.pending.append(stripped)


def _include_leading(draft: _Draft, position: int) -> None:
    if not draft.parts and draft.leading_start is None:
        draft.leading_start = position


def _breaks_value(
    context: Masking,
    index: int,
    token: str,
    stripped: str,
    parts: list[str],
    allow_verb_first: bool,
) -> bool:
    word = L.fold(stripped)
    if is_quoted(token) or has_placeholder(token) or not word or word in context.vocabulary.breaks:
        return True
    if word in context.vocabulary.verbs and not (allow_verb_first and not parts):
        return True
    if not parts:
        return False
    if _starts_announcement(context, index) or _starts_announcement(context, index, owned=True):
        return True

    return starts_reverse_announcement(context, index)


def _add_word(draft: _Draft, token_match: re.Match[str], stripped: str) -> None:
    if draft.start is None:
        draft.start = draft.leading_start if draft.leading_start is not None else token_match.start()
        draft.pending.clear()
    draft.parts.append(stripped)
    draft.end = token_match.start() + len(stripped)


def _finish_draft(draft: _Draft, index: int) -> Found | None:
    if draft.parts and draft.start is not None:
        return Found(" ".join(draft.parts), draft.start, draft.end, index)
    if draft.pending and draft.leading_start is not None:
        return Found(" ".join(draft.pending), draft.leading_start, draft.leading_end, index)

    return None


def _starts_announcement(context: Masking, index: int, owned: bool = False) -> bool:
    token = context.tokens[index].group()
    if owned:
        if not is_word(token, context.vocabulary.owners) or index + 1 >= len(context.tokens):
            return False
        index += 1
    term = match_term(context, index)
    if term is None:
        return False
    end, has_separator, _ = term

    return has_separator or _particle_end(context, end + 1) is not None


def _starts_with_placeholder(context: Masking, start: int) -> bool:
    index = _skip_joiners(context, start)

    return index < len(context.tokens) and has_placeholder(context.tokens[index].group())


def _is_nonvalue(context: Masking, token: str) -> bool:
    vocabulary = context.vocabulary

    return any(
        is_word(token, words)
        for words in (vocabulary.nonvalues, vocabulary.particles, vocabulary.for_words)
    )


def _is_disfluency(token: str) -> bool:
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
