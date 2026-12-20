from __future__ import annotations

from dataclasses import dataclass

from .scrollgrammar import ScrollPhrase as Phrase

DIRECTIONS = ("neutral", "down", "up")


def verb_phrases(patterns: dict) -> dict[str, list[str]]:
    """The scroll verb phrases of one language per direction, as written in its data.

    The listed verbs, every form the stem-and-ending families build, the light-verb
    construction ("hacer scroll") and the continuation construction ("seguí bajando").

    Args:
        patterns: One pack's `scroll_patterns` block (data/lang/<code>.yaml).

    Returns:
        Neutral, down and up phrases: the shape `scroll_patterns.verbs` has.
    """
    listed = patterns.get("verbs") or {}
    out = {direction: list(listed.get(direction) or []) for direction in DIRECTIONS}
    families = patterns.get("verb_families") or {}
    for direction in DIRECTIONS:
        for family in families.get(direction) or []:
            out[direction].extend(_forms(family))
    light = patterns.get("light_verbs") or {}
    out["neutral"].extend(_joins(light.get("verbs"), light.get("nouns")))
    continuations = patterns.get("continuations") or {}
    gerunds = continuations.get("gerunds") or {}
    for direction in DIRECTIONS:
        out[direction].extend(_joins(continuations.get("verbs"), gerunds.get(direction)))
    return out


def _forms(family: dict) -> list[str]:
    """Every ending appended to every stem ("scrolle" and "á" are "scrolleá")."""
    return [f"{stem}{ending}" for stem in family.get("stems") or []
            for ending in family.get("endings") or []]


def _joins(verbs: list[str] | None, tails: list[str] | None) -> list[str]:
    """Every verb followed by every tail ("hacer" and " scroll" are "hacer scroll")."""
    return [f"{verb} {tail}" for verb in verbs or [] for tail in tails or []]


@dataclass(frozen=True)
class BareScroll:
    prefixes: tuple[Phrase, ...]
    verbs: tuple[Phrase, ...]
    targets: tuple[Phrase, ...]
    amounts: tuple[Phrase, ...]

    def match(self, words: Phrase) -> bool:
        """Whether these words are one whole scroll request that names no direction.

        Args:
            words: The clause's words, fillers and articles dropped.

        Returns:
            True when a courtesy prefix, a directionless verb and only view or amount words
            cover the clause.
        """
        if not words or not self.verbs:
            return False
        return any(self._after_prefix(words, start) for start in self._prefix_ends(words))

    def _prefix_ends(self, words: Phrase) -> list[int]:
        ends = [0]
        ends.extend(len(phrase) for phrase in self.prefixes if words[:len(phrase)] == phrase)
        return sorted(set(ends))

    def _after_prefix(self, words: Phrase, start: int) -> bool:
        return any(words[start:start + len(verb)] == verb and self._is_view(words[start + len(verb):])
                   for verb in self.verbs)

    def _is_view(self, words: Phrase) -> bool:
        position = 0
        while position < len(words):
            width = self._view_width(words, position)
            if not width:
                return False
            position += width
        return True

    def _view_width(self, words: Phrase, position: int) -> int:
        widths = (len(phrase) for phrase in (*self.targets, *self.amounts)
                  if words[position:position + len(phrase)] == phrase)
        return max(widths, default=0)
