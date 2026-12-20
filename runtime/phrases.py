from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence

Phrase = tuple[str, ...]


class PhraseIndex(Sequence[Phrase]):
    def __init__(self, phrases: Iterable[Phrase] = ()) -> None:
        self._ordered = tuple(phrases)
        self._by_first_token = _bucket_phrases(self._ordered)

    def __len__(self) -> int:
        return len(self._ordered)

    def __iter__(self) -> Iterator[Phrase]:
        return iter(self._ordered)

    def __getitem__(
        self,
        position: int | slice,
    ) -> Phrase | tuple[Phrase, ...]:
        return self._ordered[position]

    def __contains__(self, phrase: object) -> bool:
        return phrase in self._ordered

    def __eq__(self, other: object) -> bool:
        if isinstance(other, PhraseIndex):
            return self._ordered == other._ordered
        if isinstance(other, (list, tuple)):
            return self._ordered == tuple(other)

        return NotImplemented

    def occurs_in(self, tokens: Sequence[str]) -> bool:
        """Check for a contiguous phrase using only candidates with a matching first word."""
        return any(_first_match_width(tokens, start, phrases)
                   for start, word in enumerate(tokens) if (phrases := self._by_first_token.get(word)))

    def width_at(self, tokens: Sequence[str], start: int) -> int:
        """Length of the longest phrase found at tokens[start:], zero when none."""
        if start < 0:
            return _negative_start_width(tokens, start, self._ordered)
        if start >= len(tokens):
            return 0

        candidates = self._by_first_token.get(tokens[start])
        if not candidates:
            return 0

        return _first_match_width(tokens, start, candidates)


def _bucket_phrases(ordered: tuple[Phrase, ...]) -> dict[str, tuple[Phrase, ...]]:
    buckets: dict[str, list[Phrase]] = {}
    for phrase in ordered:
        if not phrase:
            break
        buckets.setdefault(phrase[0], []).append(phrase)

    return {token: tuple(phrases) for token, phrases in buckets.items()}


def _first_match_width(tokens: Sequence[str], start: int, phrases: Sequence[Phrase]) -> int:
    token_count = len(tokens)
    for phrase in phrases:
        width = len(phrase)
        if width == 1:
            return 1
        if start + width <= token_count and tuple(tokens[start:start + width]) == phrase:
            return width

    return 0


def _negative_start_width(tokens: Sequence[str], start: int, ordered: Sequence[Phrase]) -> int:
    for phrase in ordered:
        if tuple(tokens[start:start + len(phrase)]) == phrase:
            return len(phrase)

    return 0
