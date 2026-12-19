from __future__ import annotations

from typing import Protocol

from .enums import Deed
from .schema import DeicticClause
from .vocabulary import Vocabulary, vocabulary


class LanguageRules(Protocol):
    articles: set[str]
    fillers: list[tuple[str, ...]]


class ClauseRouter(Protocol):
    def clauses(self, text: str, code: str) -> list[tuple]:
        """[(intent, verb length, folded tokens, raw tokens, text after the verb)] in spoken order."""

    def pack(self, code: str) -> LanguageRules:
        """The language's rule words."""

    def language(self, text: str, code: str) -> str:
        """The language whose pack understands the command's verb."""


def _deed(tokens: tuple[str, ...], words: Vocabulary) -> tuple[Deed, int] | None:
    """What the verb that starts the clause asks for, and how many tokens the verb has."""
    for phrase, deed in words.deeds:
        if tokens[:len(phrase)] == phrase:
            return deed, len(phrase)
    return None


def _object_positions(tokens: tuple[str, ...], start: int, words: Vocabulary, rules: LanguageRules) -> list[int]:
    """Where the words of the object are: articles and carried pronouns ("paste it here") left
    out, and a filler at the end ("abrí esto, por favor") too."""
    dropped = rules.articles | words.carried
    positions = [position for position in range(start, len(tokens)) if tokens[position] not in dropped]
    kept = tuple(tokens[position] for position in positions)
    for filler in rules.fillers:
        if filler and len(filler) <= len(kept) and kept[len(kept) - len(filler):] == filler:
            return positions[:len(positions) - len(filler)]
    return positions


def _pointing(tokens: tuple[str, ...], positions: list[int], words: Vocabulary) -> tuple[int, int] | None:
    """(where, how many tokens) of the pointing phrase when it is the whole object, alone or
    followed by one noun ("este archivo"); None for an object that says more ("this old house")."""
    said = tuple(tokens[position] for position in positions)
    for phrase in words.pointing:
        if said[:len(phrase)] != phrase:
            continue
        rest = said[len(phrase):]
        if not rest or (len(rest) == 1 and rest[0] in words.nouns):
            return positions[0], len(phrase)
        return None
    return None


def deictic_clause(tokens: tuple[str, ...], code: str, rules: LanguageRules) -> DeicticClause | None:
    """The clause read as a verb and a pointing word, or None when it is anything else."""
    words = vocabulary(code)
    found = _deed(tokens, words)
    if found is None:
        return None

    deed, verb_length = found
    positions = _object_positions(tokens, verb_length, words, rules)
    pointing = _pointing(tokens, positions, words)
    if pointing is None:
        return None

    return DeicticClause(deed, tokens, pointing[0], pointing[1])


def deictic_clauses(text: str, code: str, router: ClauseRouter) -> list[DeicticClause] | None:
    """Every clause of the text read as pointing; None when the text has a clause that does not
    point, because then the whole of it is left to the usual cascade."""
    rules = router.pack(code)
    found = [deictic_clause(tuple(clause[2]), code, rules) for clause in router.clauses(text, code)]
    if not found or any(clause is None for clause in found):
        return None
    return found
