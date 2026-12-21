from __future__ import annotations

import re
from dataclasses import dataclass

from ..lang import fold
from .words import Phrase

_SPAN = re.compile(r"\w[\w\u0300-\u036f]*(?:['’]\w[\w\u0300-\u036f]*)*")
_APOSTROPHE = re.compile(r"(?<=\w)['’](?=\w)")
_SENTENCE_ENDS = frozenset(".!?…")
_TECHNICAL_MARKERS = ("://", "@")


@dataclass(frozen=True)
class Token:
    normalized: str
    start: int
    end: int


@dataclass(frozen=True)
class Utterance:
    text: str
    tokens: tuple[Token, ...]

    @property
    def words(self) -> Phrase:
        """Normalized words of the written tokens."""
        return tuple(token.normalized for token in self.tokens)

    def drop(self, count: int) -> Utterance:
        """The utterance without its first written tokens."""
        return Utterance(self.text, self.tokens[count:])

    def take(self, start: int, end: int) -> Utterance:
        """The utterance holding only the written tokens in the range."""
        return Utterance(self.text, self.tokens[start:end])

    def raw_after(self, token_index: int) -> str:
        """Original value text after a token, keeping its own punctuation."""
        start = self.tokens[token_index].end
        raw = self.text[start:].strip()
        if raw.endswith(".") and not raw.endswith(".."):
            return raw.removesuffix(".")

        return raw


def read(text: str) -> Utterance:
    """Tokenize an utterance while keeping each word's source bounds."""
    tokens = []
    for match in _SPAN.finditer(text):
        normalized = _APOSTROPHE.sub("", fold(match.group(0)))
        if normalized:
            tokens.append(Token(normalized, match.start(), match.end()))

    return Utterance(text, tuple(tokens))


def _surrounding_token(text: str, index: int) -> str:
    start = index
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    end = index + 1
    while end < len(text) and not text[end].isspace():
        end += 1

    return text[start:end]


def _is_value_punctuation(text: str, index: int) -> bool:
    token = _surrounding_token(text, index)

    return any(marker in token for marker in _TECHNICAL_MARKERS)


def has_sentence_break(text: str) -> bool:
    """Whether sentence punctuation closes a clause before more content."""
    for index, character in enumerate(text):
        if character not in _SENTENCE_ENDS:
            continue
        following = text[index + 1:]
        if following.strip() and following[:1].isspace():
            return True
        if following[:1].isalpha() and not _is_value_punctuation(text, index):
            return True

    return False
