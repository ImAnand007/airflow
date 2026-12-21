from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from .. import lang
from .clean import words
from .enums import ScopeKind
from .limits import MAX_RECALL_FACTS
from .schema import Fact, Scope

_FUNCTION_WORD_KEYS = ("articles", "determiners", "fillers", "conjunctions", "secret_particles")
_ROUTING_LANGUAGE_CODES = ("en", "es")
_PHRASE_MATCH_SCORE = 2
_TERMS_MATCH_SCORE = 1
_MINIMUM_KEY_WORD_CHARACTERS = 3


@dataclass(frozen=True)
class _Command:
    words: tuple[str, ...]
    unique_words: frozenset[str]


def relevant(facts: list[Fact], command: str, scope: Scope) -> list[Fact]:
    """At most MAX_RECALL_FACTS facts in the scope that share a whole word with the command.

    Key matches rank above value matches whatever their counts, then newer facts first. Common
    function words from the installed language packs never count as keywords.
    """
    keywords = set(words(command)) - _function_words()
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
    share a key. A fact matches only when the command contains its whole key phrase or every
    meaningful key word, folded by case and accents. Values never trigger a match, and keys
    that are only function, short or numeric words never match.
    """
    command_text = _parse_command(command)
    if not command_text.words:
        return []

    ranked: dict[str, tuple[tuple[bool, int, int], Fact]] = {}
    for position, fact in enumerate(facts):
        if not _is_in_planner_scope(fact.scope, scope):
            continue
        score = _score_key_match(fact, command_text)
        if not score:
            continue

        rank = (fact.scope.kind is ScopeKind.APP, score, position)
        existing = ranked.get(fact.key)
        if existing is None or rank > existing[0]:
            ranked[fact.key] = (rank, fact)

    ordered = sorted(ranked.values(), key=lambda entry: entry[0], reverse=True)
    return [fact for _, fact in ordered[:MAX_RECALL_FACTS]]


def _parse_command(text: str) -> _Command:
    found = words(text)
    return _Command(found, frozenset(found))


def _is_in_planner_scope(fact_scope: Scope, scope: Scope) -> bool:
    if fact_scope == scope:
        return True
    return scope.kind is ScopeKind.APP and fact_scope.kind is ScopeKind.GLOBAL


def _score_key_match(fact: Fact, command: _Command) -> int:
    key_words = words(fact.key)
    function_words = _function_words()
    meaningful = [word for word in key_words if word not in function_words]
    if not any(_is_specific_key_word(word) for word in meaningful):
        return 0
    if _contains_phrase(command.words, key_words):
        return _PHRASE_MATCH_SCORE
    if all(word in command.unique_words for word in meaningful):
        return _TERMS_MATCH_SCORE
    return 0


def _is_specific_key_word(word: str) -> bool:
    return len(word) >= _MINIMUM_KEY_WORD_CHARACTERS and any(letter.isalpha() for letter in word)


def _contains_phrase(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    if len(needle) > len(haystack):
        return False
    width = len(needle)
    return any(haystack[start:start + width] == needle for start in range(len(haystack) - width + 1))


def _score(fact: Fact, keywords: set[str]) -> tuple[int, int]:
    key_hits = len(keywords & set(words(fact.key)))
    value_hits = len(keywords & set(words(fact.value)))
    return key_hits, value_hits


@cache
def _function_words() -> frozenset[str]:
    ignored: set[str] = set()
    for code in _ROUTING_LANGUAGE_CODES:
        ignored.update(_pack_function_words(lang.document(code)))
    return frozenset(ignored)


def _pack_function_words(document: object) -> set[str]:
    if not isinstance(document, dict):
        return set()
    fast = document.get("fast")
    if not isinstance(fast, dict):
        return set()
    return _words_from_lists(fast)


def _words_from_lists(fast: dict[str, object]) -> set[str]:
    found: set[str] = set()
    for name in _FUNCTION_WORD_KEYS:
        found.update(_list_words(fast.get(name)))
    return found


def _list_words(entries: object) -> set[str]:
    if not isinstance(entries, list):
        return set()
    return {word for entry in entries if isinstance(entry, str) for word in words(entry)}
