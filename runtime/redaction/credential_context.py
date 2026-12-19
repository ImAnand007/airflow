from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .. import lang as L
from .secret_spans import TRAILING_PUNCTUATION


@dataclass(frozen=True)
class Collocation:
    words: tuple[str, ...]
    term_offset: int


@dataclass(frozen=True)
class CredentialContext:
    collocations: dict[str, tuple[Collocation, ...]]
    particles: frozenset[str]


def is_contextual_non_secret(tokens: list[re.Match[str]], index: int, lang: str) -> bool:
    """Return whether the credential term at the token index has an ordinary non-secret meaning."""
    context = _context(lang)
    term = _folded_word(tokens[index].group())
    candidates = context.collocations.get(term)
    if not candidates:
        return False
    if _announces_value(tokens, index, context.particles):
        return False

    return any(_matches(tokens, index, candidate) for candidate in candidates)


def _announces_value(tokens: list[re.Match[str]], index: int, particles: frozenset[str]) -> bool:
    token = tokens[index].group()
    if ":" in token or "=" in token:
        return True
    if index + 1 >= len(tokens):
        return False

    return _folded_word(tokens[index + 1].group()) in particles


def _matches(tokens: list[re.Match[str]], index: int, collocation: Collocation) -> bool:
    start = index - collocation.term_offset
    if start < 0 or start + len(collocation.words) > len(tokens):
        return False
    for offset, expected in enumerate(collocation.words):
        token = tokens[start + offset].group()
        if start + offset != index and token != token.rstrip(TRAILING_PUNCTUATION):
            return False
        if _folded_word(token) != expected:
            return False

    return True


@lru_cache(maxsize=None)
def _context(lang: str) -> CredentialContext:
    fast = L.load(lang).fast or {}
    return CredentialContext(
        collocations=_collocations(fast.get("secret_context_phrases")),
        particles=_folded(fast.get("secret_particles")),
    )


def _collocations(raw: object) -> dict[str, tuple[Collocation, ...]]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, tuple[Collocation, ...]] = {}
    for term, phrases in raw.items():
        if not isinstance(phrases, list):
            continue
        matches = _phrase_matches(str(term), phrases)
        if matches:
            result[L.fold(str(term)).strip()] = matches

    return result


def _phrase_matches(term: str, phrases: list[object]) -> tuple[Collocation, ...]:
    term_words = L.fold(term).split()
    if len(term_words) != 1:
        return ()
    matches = (
        collocation for collocation in (_collocation(term_words[0], phrase) for phrase in phrases)
        if collocation is not None
    )

    return tuple(matches)


def _collocation(term: str, phrase: object) -> Collocation | None:
    words = tuple(L.fold(str(phrase)).split())
    if term not in words:
        return None

    return Collocation(words, words.index(term))


def _folded(words: object) -> frozenset[str]:
    if not isinstance(words, list):
        return frozenset()
    return frozenset(L.fold(str(word)).strip() for word in words if str(word).strip())


def _folded_word(token: str) -> str:
    return L.fold(token.rstrip(TRAILING_PUNCTUATION))
