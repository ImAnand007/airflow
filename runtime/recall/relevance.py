from __future__ import annotations

from functools import cache

from .. import lang
from .clean import words
from .limits import MAX_RECALL_FACTS
from .schema import Fact, Scope

_FUNCTION_WORD_KEYS = ("articles", "determiners", "fillers", "conjunctions", "secret_particles")


def relevant(facts: list[Fact], command: str, scope: Scope) -> list[Fact]:
    """At most MAX_RECALL_FACTS facts in the scope that share a whole word with the command.

    Key matches rank above value matches, then newer facts first. Common function words from
    the installed language packs never count as keywords.
    """
    keywords = set(words(command)) - _function_words()
    if not keywords:
        return []
    scored: list[tuple[int, int, Fact]] = []
    for position, fact in enumerate(facts):
        if fact.scope != scope:
            continue
        score = _score(fact, keywords)
        if score:
            scored.append((score, position, fact))
    scored.sort(key=lambda entry: (-entry[0], -entry[1]))
    return [fact for _, _, fact in scored[:MAX_RECALL_FACTS]]


def _score(fact: Fact, keywords: set[str]) -> int:
    key_words = set(words(fact.key))
    value_words = set(words(fact.value))
    return 2 * len(keywords & key_words) + len(keywords & value_words)


@cache
def _function_words() -> frozenset[str]:
    ignored: set[str] = set()
    for code in lang.available():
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
