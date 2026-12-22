from __future__ import annotations

import re

_OPEN_TO_CLOSE: dict[str, str] = {
    '"': '"',
    "“": "”",
    "„": "“",
    "«": "»",
    "‘": "’",
    "`": "`",
    "'": "'",
}
_SINGLE_QUOTATION_MARKS = "'’‘"
_QUOTATION_MARKS = "".join(dict.fromkeys([*_OPEN_TO_CLOSE, *_OPEN_TO_CLOSE.values()]))
_QUOTATION_PATTERN = re.compile(f"[{re.escape(_QUOTATION_MARKS)}]")


def _is_inner_apostrophe(text: str, index: int) -> bool:
    """Whether a single quotation mark is an apostrophe inside a word."""
    if index == 0 or index + 1 >= len(text):
        return False
    if text[index] not in _SINGLE_QUOTATION_MARKS:
        return False

    return text[index - 1].isalnum() and text[index + 1].isalnum()


def _opens_quotation(text: str, index: int) -> bool:
    """Whether a quotation starts at this character."""
    character = text[index]
    if character not in _OPEN_TO_CLOSE:
        return False
    if character in _SINGLE_QUOTATION_MARKS and _is_inner_apostrophe(text, index):
        return False
    if character != "'":
        return True

    before = index == 0 or not text[index - 1].isalnum()
    after = index + 1 < len(text) and not text[index + 1].isspace()

    return before and after


def _closes_quotation(text: str, index: int, closer: str) -> bool:
    """Whether the closing character ends a quotation here."""
    if text[index] != closer:
        return False
    if closer in _SINGLE_QUOTATION_MARKS and _is_inner_apostrophe(text, index):
        return False

    return True


def _find_closer_end(text: str, opening: int, closer: str) -> int | None:
    """Return the index just after the closing mark, or None when it stays unclosed."""
    closing = text.find(closer, opening + 1)
    while closing != -1:
        if _closes_quotation(text, closing, closer):
            return closing + 1
        closing = text.find(closer, closing + 1)

    return None


def find_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Return the character spans of quoted text, quotation marks included.

    An unclosed quotation runs to the end of the text so nothing inside it can act as a command.
    """
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        match = _QUOTATION_PATTERN.search(text, index)
        if match is None:
            break

        index = match.start()
        if not _opens_quotation(text, index):
            index += 1
            continue

        end = _find_closer_end(text, index, _OPEN_TO_CLOSE[text[index]])
        if end is None:
            found.append((index, len(text)))
            break

        found.append((index, end))
        index = end

    return tuple(found)


def is_inside(ranges: tuple[tuple[int, int], ...], start: int, end: int) -> bool:
    """Whether the character range lies inside any of the quoted spans."""
    return any(begin < end and start < finish for begin, finish in ranges)


def has_quotation(text: str) -> bool:
    """Whether the text contains quoted content."""
    return bool(find_spans(text))


def include_quotation(text: str, start: int, end: int) -> str:
    """Return text[start:end] with the quotation marks restored when an edge cuts through a span."""
    opening_mark = ""
    closing_mark = ""
    for begin, finish in find_spans(text):
        if not (begin < end and start < finish):
            continue
        if begin < start:
            opening_mark = text[begin]
        if finish > end and text[finish - 1] == _OPEN_TO_CLOSE[text[begin]]:
            closing_mark = text[finish - 1]

    return opening_mark + text[start:end] + closing_mark


def as_written(text: str, token: re.Pattern[str], words: list[str]) -> str:
    """The part of a sentence that these words of it are, with what stands between them: "16:30", an address."""
    found = list(token.finditer(text))
    said = [match[0] for match in found]
    place = next((at for at in range(len(said)) if words and said[at:at + len(words)] == words), None)
    if place is None:
        return " ".join(words)

    return include_quotation(text, found[place].start(), found[place + len(words) - 1].end())


def _quotation_mark_indices(text: str) -> set[int]:
    """Indices of the quotation marks that open or close a scanned span."""
    indices: set[int] = set()
    for start, end in find_spans(text):
        indices.add(start)
        if end > start + 1 and text[end - 1] == _OPEN_TO_CLOSE[text[start]]:
            indices.add(end - 1)

    return indices


def strip_quotation_marks(words: list[str]) -> list[str]:
    """Remove quotation marks around words, keeping apostrophes and punctuation inside them."""
    joined = " ".join(words)
    removable = _quotation_mark_indices(joined)
    cleaned: list[str] = []
    offset = 0
    for word in words:
        kept = "".join(
            character for index, character in enumerate(word, start=offset)
            if index not in removable
        )
        if kept:
            cleaned.append(kept)
        offset += len(word) + 1

    return cleaned
