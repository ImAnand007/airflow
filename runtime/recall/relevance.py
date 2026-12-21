from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from .. import lang
from .clean import words
from .enums import ScopeKind
from .limits import MAX_RECALL_FACTS
from .schema import Fact, Scope

_FUNCTION_WORD_KEYS = ("articles", "determiners", "fillers", "conjunctions", "secret_particles")
_MINIMUM_KEY_WORD_CHARACTERS = 3


@dataclass(frozen=True)
class _StopWords:
    single: frozenset[str]
    phrases: tuple[tuple[str, ...], ...]

    def remaining(self, tokens: tuple[str, ...]) -> tuple[str, ...]:
        present = set(tokens)
        covered = [token in self.single for token in tokens]
        for phrase in self.phrases:
            if phrase[0] in present:
                for start in _phrase_starts(tokens, phrase):
                    covered[start:start + len(phrase)] = [True] * len(phrase)
        return tuple(token for token, hidden in zip(tokens, covered, strict=True) if not hidden)


def relevant(facts: list[Fact], command: str, scope: Scope) -> list[Fact]:
    """At most MAX_RECALL_FACTS facts in the scope that share a whole word with the command.

    Key matches rank above value matches whatever their counts, then newer facts first. Common
    function words from the routing language packs never count as keywords.
    """
    keywords = set(_stop_words().remaining(words(command)))
    if not keywords:
        return []

    scored: list[tuple[tuple[int, int], int, Fact]] = []
    for position, fact in enumerate(facts):
        if fact.scope != scope:
            continue
        score = _score(fact, keywords)
        if any(score):
            scored.append((score, position, fact))

    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [fact for _, _, fact in scored[:MAX_RECALL_FACTS]]


def planner_matches(facts: list[Fact], command: str, scope: Scope) -> list[Fact]:
    """The bounded facts relevant to a planner command in the explicit app or global scope.

    An app scope reads that app's facts and global facts, preferring the app fact when both
    share a key. A fact matches only when the command contains its whole key as one contiguous
    phrase of folded whole words. Values never trigger a match, and keys that are only function,
    short or numeric words never match.
    """
    command_words = words(command)
    if not command_words:
        return []

    ranked: dict[str, tuple[tuple[bool, int], Fact]] = {}
    for position, fact in enumerate(facts):
        if not _is_in_planner_scope(fact.scope, scope):
            continue
        if not _matches_key(fact.key, command_words):
            continue

        rank = (fact.scope.kind is ScopeKind.APP, position)
        existing = ranked.get(fact.key)
        if existing is None or rank > existing[0]:
            ranked[fact.key] = (rank, fact)

    ordered = sorted(ranked.values(), key=lambda entry: entry[0], reverse=True)
    return [fact for _, fact in ordered[:MAX_RECALL_FACTS]]


def _is_in_planner_scope(fact_scope: Scope, scope: Scope) -> bool:
    if fact_scope == scope:
        return True
    return scope.kind is ScopeKind.APP and fact_scope.kind is ScopeKind.GLOBAL


def _matches_key(key: str, command_words: tuple[str, ...]) -> bool:
    key_words = words(key)
    meaningful = _stop_words().remaining(key_words)
    if not any(_is_specific_key_word(word) for word in meaningful):
        return False
    return _contains_phrase(command_words, key_words)


def _is_specific_key_word(word: str) -> bool:
    return len(word) >= _MINIMUM_KEY_WORD_CHARACTERS and any(letter.isalpha() for letter in word)


def _contains_phrase(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    return bool(_phrase_starts(haystack, needle))


def _phrase_starts(haystack: tuple[str, ...], needle: tuple[str, ...]) -> list[int]:
    width = len(needle)
    if width == 0 or width > len(haystack):
        return []
    return [start for start in range(len(haystack) - width + 1) if haystack[start:start + width] == needle]


def _score(fact: Fact, keywords: set[str]) -> tuple[int, int]:
    key_hits = len(keywords & set(words(fact.key)))
    value_hits = len(keywords & set(words(fact.value)))
    return key_hits, value_hits


@cache
def _stop_words() -> _StopWords:
    single: set[str] = set()
    phrases: set[tuple[str, ...]] = set()
    for code in lang.fallbacks():
        pack_single, pack_phrases = _pack_stop_words(lang.document(code))
        single.update(pack_single)
        phrases.update(pack_phrases)
    return _StopWords(frozenset(single), tuple(sorted(phrases)))


def _pack_stop_words(document: object) -> tuple[set[str], set[tuple[str, ...]]]:
    if not isinstance(document, dict):
        return set(), set()
    fast = document.get("fast")
    if not isinstance(fast, dict):
        return set(), set()
    entries = [found for name in _FUNCTION_WORD_KEYS for found in _entry_words(fast.get(name))]
    single = {entry[0] for entry in entries if len(entry) == 1}
    phrases = {entry for entry in entries if len(entry) > 1}
    return single, phrases


def _entry_words(entries: object) -> list[tuple[str, ...]]:
    if not isinstance(entries, list):
        return []
    strings = [entry for entry in entries if isinstance(entry, str)]
    return [found for entry in strings if (found := words(entry))]
