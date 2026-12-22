from __future__ import annotations

from dataclasses import dataclass

from .phrases import PhraseIndex

_WORDS_BEFORE_THING = 1
_POSSESSIVE_ENDINGS = ("'s", "’s")


@dataclass(frozen=True)
class OwnThings:
    owners: frozenset[str]
    things: PhraseIndex
    joins: PhraseIndex
    openings: PhraseIndex
    web_verbs: frozenset[str]

    def are_searched(self, tokens: list[str], verb_length: int) -> bool:
        """Whether a search asks for a file, a message or a paper that only the user has.

        Args:
            tokens: Folded words of the clause.
            verb_length: How many of them are the search verb.

        Returns:
            True only for the things the language pack lists, never for a verb that names the web.
        """
        if not self.web_verbs.isdisjoint(tokens[:verb_length]):
            return False

        subject = tokens[verb_length:]
        if self.openings.width_at(subject, 0):
            return True
        if not subject or subject[0] not in self.owners:
            return False

        return self._starts_with_thing(subject[1:])

    def _starts_with_thing(self, words: list[str]) -> bool:
        for start in range(_WORDS_BEFORE_THING + 1):
            width = self.things.width_at(words, start)
            if width:
                end = start + width
                return end == len(words) or self.joins.width_at(words, end) > 0
            if start < len(words) and words[start].endswith(_POSSESSIVE_ENDINGS):
                return False

        return False
