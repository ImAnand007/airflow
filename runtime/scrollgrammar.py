from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple

ScrollPhrase = tuple[str, ...]
ScrollVerb = tuple[ScrollPhrase, str | None]
DirectionalPhrase = tuple[ScrollPhrase, str]


class ScrollMatch(NamedTuple):
    direction: str | None
    can_extend: bool


@dataclass(frozen=True)
class ScrollGrammar:
    prefixes: tuple[ScrollPhrase, ...]
    verbs: tuple[ScrollVerb, ...]
    targets: tuple[ScrollPhrase, ...]
    amounts: tuple[ScrollPhrase, ...]
    directions: tuple[DirectionalPhrase, ...]

    def match(self, words: tuple[str, ...]) -> ScrollMatch:
        """Identify a scroll direction and whether more words could complete it."""
        if not words or not self.verbs:
            return ScrollMatch(None, False)

        starts = {0}
        for phrase in self.prefixes:
            if words[:len(phrase)] == phrase:
                starts.add(len(phrase))

        extendable = False
        for start in sorted(starts):
            match = self._after_prefix(words, start)
            if match.direction is not None:
                return match
            extendable = extendable or match.can_extend

        return ScrollMatch(None, extendable)

    def _after_prefix(self, words: tuple[str, ...], start: int) -> ScrollMatch:
        if start == len(words):
            return ScrollMatch(None, False)

        extendable = False
        remaining = len(words) - start
        for phrase, implied in self.verbs:
            starts_verb = words[start:start + len(phrase)] == phrase
            if not starts_verb and len(phrase) > remaining and phrase[:remaining] == words[start:]:
                extendable = True
            if not starts_verb:
                continue

            match = _Reachability(self, words[start + len(phrase):], implied).resolve()
            if match.direction is not None:
                return match
            extendable = extendable or match.can_extend

        return ScrollMatch(None, extendable)


@dataclass
class _Reachability:
    grammar: ScrollGrammar
    tokens: tuple[str, ...]
    implied: str | None
    positions: dict[int, set[str | None]] = field(default_factory=lambda: {0: {None}})

    def resolve(self) -> ScrollMatch:
        for position in range(len(self.tokens)):
            for found in tuple(self.positions.get(position, ())):
                self._advance(position, found)

        endings = self.positions.get(len(self.tokens), set())
        direction = self._direction(endings)
        if direction is not None:
            return ScrollMatch(direction, False)
        if endings:
            return ScrollMatch(None, True)

        return ScrollMatch(None, self._has_extendable_tail())

    def _advance(self, position: int, found: str | None) -> None:
        self._advance_targets(position, found)
        if found is not None:
            return

        for phrase, direction in self.grammar.directions:
            if self.tokens[position:position + len(phrase)] != phrase:
                continue
            if self.implied is not None and direction != self.implied:
                continue
            self._reach(position + len(phrase), direction)

    def _advance_targets(self, position: int, found: str | None) -> None:
        for phrase in (*self.grammar.targets, *self.grammar.amounts):
            if self.tokens[position:position + len(phrase)] == phrase:
                self._reach(position + len(phrase), found)

    def _reach(self, position: int, found: str | None) -> None:
        self.positions.setdefault(position, set()).add(found)

    def _direction(self, endings: set[str | None]) -> str | None:
        if self.implied is not None:
            return self.implied if endings else None

        candidates = sorted(value for value in endings if value is not None)
        return candidates[0] if candidates else None

    def _has_extendable_tail(self) -> bool:
        for position, states in self.positions.items():
            if position >= len(self.tokens):
                continue
            tail = self.tokens[position:]
            if any(self._tail_can_extend(tail, found) for found in states):
                return True

        return False

    def _tail_can_extend(self, tail: tuple[str, ...], found: str | None) -> bool:
        phrases = (*self.grammar.targets, *self.grammar.amounts)
        if any(len(phrase) > len(tail) and phrase[:len(tail)] == tail for phrase in phrases):
            return True
        if found is not None:
            return False

        return any(len(phrase) > len(tail) and phrase[:len(tail)] == tail
                   and (self.implied is None or direction == self.implied)
                   for phrase, direction in self.grammar.directions)
