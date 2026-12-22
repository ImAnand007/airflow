from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import lang as L

_NO_PLACE = 0


@dataclass(frozen=True)
class OwnPlaces:
    owners: frozenset[str]
    named: frozenset[tuple[str, ...]]
    owned: frozenset[tuple[str, ...]]
    topic_starts: frozenset[str]
    kept_things: frozenset[str]
    thing_links: frozenset[str]
    purposes: frozenset[str]

    def named_width(self, words: Sequence[str], start: int) -> int:
        """The words at start that name a place which needs no owner to be private, zero when none."""
        return _width_at(self.named, words, start)

    def owned_width(self, words: Sequence[str], start: int) -> int:
        """The words at start that name a place which is private once it has an owner, zero when none."""
        return _width_at(self.named | self.owned, words, start)


def read_own_places(block: Mapping[str, Sequence[str]] | None) -> OwnPlaces:
    """Read the places of one language pack that keep the person's own things.

    Args:
        block: The `own_places` block, or None for a language without one, which knows no place.
    """
    lists = block or {}

    return OwnPlaces(
        owners=_words(lists.get("owners")),
        named=_names(lists.get("named")),
        owned=_names(lists.get("owned")),
        topic_starts=_words(lists.get("topic_starts")),
        kept_things=_words(lists.get("kept_things")),
        thing_links=_words(lists.get("thing_links")),
        purposes=_words(lists.get("purposes")),
    )


def _words(words: Sequence[str] | None) -> frozenset[str]:
    return frozenset(L.fold(word) for word in words or ())


def _names(names: Sequence[str] | None) -> frozenset[tuple[str, ...]]:
    return frozenset(tuple(L.fold(name).split()) for name in names or ())


def _width_at(names: frozenset[tuple[str, ...]], words: Sequence[str], start: int) -> int:
    return max((len(name) for name in names if tuple(words[start:start + len(name)]) == name), default=_NO_PLACE)
