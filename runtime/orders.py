from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import lang as L
from .phrases import PhraseIndex


@dataclass(frozen=True)
class Orders:
    verbs: frozenset[str]
    whole: frozenset[str]           # a verb with its pronoun joined, an order by itself ("reservalo")
    objects: frozenset[str]         # what opens the thing a verb is done to ("the", "two")
    pronouns: frozenset[str]        # said after any verb, listed or not ("call them")
    never: frozenset[str]           # words that are no order before a pronoun ("let it be", "why it rains")
    purposes: PhraseIndex           # what opens what something is for: verbs that follow are more of it ("apps to")

    def begins(self, words: Sequence[str], start: int) -> bool:
        """Whether what begins at start is asked of what was found, told by its shape and not by its verb alone."""
        verb, following = [*words[start:start + 2], "", ""][:2]
        if verb in self.whole:
            return True

        return following in self.objects and verb in self.verbs or following in self.pronouns and verb not in self.never

    def is_for_a_purpose(self, words: Sequence[str]) -> bool:
        """Whether a search names what something is for, which two verbs may tell ("apps to record and share")."""
        return self.purposes.occurs_in(words)


def read_orders(block: Mapping[str, Sequence[str]] | None) -> Orders:
    """Read how one language asks for something more after a search.

    Args:
        block: The `search_orders` block, or None for a language without one, where only listed breaks count.
    """
    lists = {name: _words(words) for name, words in (block or {}).items()}
    verbs, never = lists.get("verbs", frozenset()), lists.get("never", frozenset())
    joined = {verb + pronoun for verb in verbs for pronoun in lists.get("joined", ())}

    purposes = PhraseIndex(tuple(phrase.split()) for phrase in lists.get("purposes", ()))

    return Orders(verbs, frozenset(joined) - never, lists.get("objects", frozenset()),
                  lists.get("pronouns", frozenset()), never, purposes)


def _words(words: Sequence[str]) -> frozenset[str]:
    return frozenset(L.fold(str(word)) for word in words)
