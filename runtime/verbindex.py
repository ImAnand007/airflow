from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

VerbPhrase = tuple[tuple[str, ...], str]
VideoPhrase = tuple[str, ...]


def _matches_at(tokens: Sequence[str], start: int, phrase: Sequence[str]) -> bool:
    if start < 0 or start + len(phrase) > len(tokens):
        return False

    for offset, word in enumerate(phrase):
        if tokens[start + offset] != word:
            return False

    return True


class VerbIndex:
    def __init__(self, verbs: Iterable[VerbPhrase]) -> None:
        grouped: dict[str, list[VerbPhrase]] = {}
        single_word: list[tuple[str, str]] = []
        for phrase, intent in verbs:
            if not phrase:
                continue
            grouped.setdefault(phrase[0], []).append((phrase, intent))
            if len(phrase) == 1:
                single_word.append((phrase[0], intent))

        self._by_first = {word: tuple(entries) for word, entries in grouped.items()}
        self._single_word = tuple(single_word)

    def find(self, tokens: Sequence[str], start: int) -> tuple[int, str] | None:
        """The first verb phrase matching at this position, as (length, intent), or None."""
        if start < 0 or start >= len(tokens):
            return None

        for phrase, intent in self._by_first.get(tokens[start], ()):
            if _matches_at(tokens, start, phrase):
                return len(phrase), intent

        return None

    def starts_within(self, tokens: Sequence[str], start: int, end: int) -> bool:
        """Whether a verb phrase begins at start and ends no later than end."""
        if start < 0 or start >= end or start >= len(tokens):
            return False

        for phrase, _ in self._by_first.get(tokens[start], ()):
            if start + len(phrase) <= end and _matches_at(tokens, start, phrase):
                return True

        return False

    def find_near(self, token: str, is_near: Callable[[str, str], bool]) -> str | None:
        """Intent of the first single-word verb near this token, or None."""
        for word, intent in self._single_word:
            if is_near(token, word):
                return intent

        return None


class VideoPrefixIndex:
    def __init__(self, prefixes: Iterable[VideoPhrase]) -> None:
        grouped: dict[str, list[VideoPhrase]] = {}
        for phrase in prefixes:
            if phrase:
                grouped.setdefault(phrase[0], []).append(phrase)

        self._by_first = {word: tuple(phrases) for word, phrases in grouped.items()}

    def occurs_in(self, tokens: Sequence[str]) -> bool:
        """Whether any video prefix occurs as a contiguous token sequence."""
        for start, token in enumerate(tokens):
            for phrase in self._by_first.get(token, ()):
                if _matches_at(tokens, start, phrase):
                    return True

        return False
