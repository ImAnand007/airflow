from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from .. import lang

_WORD = re.compile(r"\w+", re.UNICODE)
_MINIMUM_PREFIX = 4
_MINIMUM_ASCII_TOKEN = 2
_SAME_WORD = 0.6                # "exportalo" says "exportar"; "comment" does not say "command"
_SHORT_WORD = 4                 # "exportá a pdf" names "Exportar como PDF"
_WORD_CACHE_SIZE = 4096
_COMMAND_CACHE_SIZE = 256
_SCORE_CACHE_SIZE = 8192        # several commands' worth of the labels of a large screen
_FUNCTION_WORD_KEYS = ("articles", "determiners", "fillers", "conjunctions", "secret_particles")


@dataclass(frozen=True)
class _StopWords:
    single: frozenset[str]
    phrases: tuple[tuple[str, ...], ...]

    def removes(self, raw_token: str, token: str) -> bool:
        """Whether one command token is filler or an article rather than a specific term."""
        return token in self.single and not _is_short_acronym(raw_token, token)


def _fold_token(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _is_short_acronym(raw_token: str, token: str) -> bool:
    return token.isascii() and len(token) < _MINIMUM_PREFIX and raw_token.isupper()


@lru_cache(maxsize=_WORD_CACHE_SIZE)
def words(text: str) -> tuple[str, ...]:
    """Normalized words of a label or command, in order, without accents or case."""
    normalized: list[str] = []
    for raw in _WORD.findall(text or ""):
        cleaned = _fold_token(raw)
        if cleaned:
            normalized.append(cleaned)
    return tuple(normalized)


@lru_cache(maxsize=_COMMAND_CACHE_SIZE)
def command_words(transcript: str) -> tuple[str, ...]:
    """Distinct command words worth matching, without fillers and articles when a specific term remains."""
    tokens = [(raw, _fold_token(raw)) for raw in _WORD.findall(transcript or "")]
    tokens = [(raw, token) for raw, token in tokens if token and _is_matchable(token)]
    selected = _without_stop_words(tokens)
    seen: dict[str, None] = {}
    for _, token in selected:
        seen.setdefault(token, None)
    return tuple(seen)


def word_overlap(command_word: str, label_word: str) -> float:
    """How strongly one command word matches one label word, from 0 to 1."""
    if command_word == label_word:
        return 1.0
    if command_word[:_MINIMUM_PREFIX] != label_word[:_MINIMUM_PREFIX]:
        return 0.0

    common = 0
    for left, right in zip(command_word, label_word):
        if left != right:
            break
        common += 1
    return round(common / max(len(command_word), len(label_word)), 4)


@lru_cache(maxsize=_SCORE_CACHE_SIZE)
def label_score(label: str, commands: tuple[str, ...]) -> float:
    """Total command overlap of one screen label, kept because each turn scores the same screen again."""
    label_words = words(label)
    return sum(max((word_overlap(command, word) for word in label_words), default=0.0) for command in commands)


@lru_cache(maxsize=_WORD_CACHE_SIZE)
def is_named(name: str, commands: tuple[str, ...]) -> bool:
    """Whether the command says a name: every word but the articles, and but one short word of a longer name."""
    fillers = _stop_words().single
    telling = [word for word in words(name) if word not in fillers]
    unsaid = [word for word in telling if not is_said(word, commands)]
    if not unsaid:
        return bool(telling)

    return len(unsaid) == 1 and len(unsaid[0]) <= _SHORT_WORD and len(telling) > 2


def is_said(word: str, said: Iterable[str]) -> bool:
    """Whether a word is among the said ones, in this form or in another of the same word."""
    return any(word_overlap(other, word) >= _SAME_WORD for other in said)


def _is_matchable(token: str) -> bool:
    return len(token) >= _MINIMUM_ASCII_TOKEN or not token.isascii()


def _without_stop_words(tokens: list[tuple[str, str]]) -> list[tuple[str, str]]:
    stop_words = _stop_words()
    hidden = [stop_words.removes(raw, token) for raw, token in tokens]
    present = {token for _, token in tokens}
    for phrase in stop_words.phrases:
        if phrase[0] not in present:
            continue
        for start in _phrase_starts(tokens, phrase):
            hidden[start:start + len(phrase)] = [True] * len(phrase)
    remaining = [pair for pair, is_hidden in zip(tokens, hidden, strict=True) if not is_hidden]
    return remaining or tokens


def _phrase_starts(tokens: list[tuple[str, str]], phrase: tuple[str, ...]) -> list[int]:
    width = len(phrase)
    if not width or width > len(tokens):
        return []
    return [start for start in range(len(tokens) - width + 1)
            if tuple(token for _, token in tokens[start:start + width]) == phrase]


@lru_cache(maxsize=1)
def _stop_words() -> _StopWords:
    single: set[str] = set()
    phrases: set[tuple[str, ...]] = set()
    for code in lang.available():
        pack_single, pack_phrases = _pack_stop_words(code)
        single.update(pack_single)
        phrases.update(pack_phrases)
    return _StopWords(frozenset(single), tuple(sorted(phrases)))


def _pack_stop_words(code: str) -> tuple[set[str], set[tuple[str, ...]]]:
    fast = lang.document(code).get("fast")
    if not isinstance(fast, dict):
        return set(), set()

    entries = [folded for name in _FUNCTION_WORD_KEYS for entry in _listed_words(fast.get(name))
               if (folded := words(entry))]
    single = {entry[0] for entry in entries if len(entry) == 1}
    phrases = {entry for entry in entries if len(entry) > 1}
    return single, phrases


def _listed_words(entries: object) -> list[str]:
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, str)]
