from __future__ import annotations

from .limits import (APPROXIMATE_LAG_IN_SECONDS, APPROXIMATE_LEAD_IN_SECONDS, EXACT_LAG_IN_SECONDS,
                     EXACT_LEAD_IN_SECONDS)
from .schema import Heard, Located, Sentence, Span, Window


def _find(haystack: tuple[str, ...], needle: tuple[str, ...], start: int) -> int | None:
    """Where `needle` first appears in `haystack` at or after `start`."""
    for at in range(start, len(haystack) - len(needle) + 1):
        if haystack[at:at + len(needle)] == needle:
            return at
    return None


def _pointing_positions(sentence: Sentence) -> list[tuple[int, int]] | None:
    """(token, length) of each clause's pointing phrase, counted in the sentence's tokens."""
    positions, cursor = [], 0
    for clause in sentence.clauses:
        at = _find(sentence.tokens, clause.tokens, cursor)
        if at is None:
            return None
        positions.append((at + clause.pointing_at, clause.pointing_length))
        cursor = at + len(clause.tokens)
    return positions


def _window(heard: Heard, words: list[int]) -> Window:
    """The span of the words, and around it from a little before the first to a little after the last."""
    lead, lag = ((EXACT_LEAD_IN_SECONDS, EXACT_LAG_IN_SECONDS) if heard.is_exact
                 else (APPROXIMATE_LEAD_IN_SECONDS, APPROXIMATE_LAG_IN_SECONDS))
    said = Span(heard.words[words[0]].start_in_seconds, heard.words[words[-1]].end_in_seconds)
    return Window(said, Span(said.start_in_seconds - lead, said.end_in_seconds + lag))


def pointing_windows(heard: Heard, sentence: Sentence, searched_from: int) -> Located | None:
    """When to look at the pointer for each pointing word of the sentence: the sentence is found
    among the words heard after the part an earlier sentence was found in, and each pointing
    phrase takes the times of the words it was said in. None when the sentence is not there
    (another hearing changed the words): an earlier sentence's words are never taken instead."""
    spoken = [(token, index) for index, word in enumerate(heard.words) for token in word.tokens]
    spoken_tokens = tuple(token for token, _ in spoken)
    offset = _find(spoken_tokens, sentence.tokens, searched_from)
    positions = _pointing_positions(sentence)
    if offset is None or positions is None:
        return None

    windows = []
    for at, length in positions:
        words = sorted({spoken[offset + token][1] for token in range(at, at + length)})
        windows.append(_window(heard, words))
    return Located(tuple(windows), offset + len(sentence.tokens))
