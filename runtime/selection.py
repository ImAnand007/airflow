from __future__ import annotations

import re


def find_text(value: str, text: str) -> tuple[int, int]:
    """Locate `text` in `value` as (start, length) in characters, or (-1, 0) when absent.

    Exact matches come first, then case-insensitive matches, then matches with any run of
    whitespace between the words.
    """
    at = value.find(text)
    if at >= 0:
        return at, len(text)

    lowered, wanted = value.lower(), text.lower()
    if len(lowered) == len(value) and len(wanted) == len(text):
        at = lowered.find(wanted)
        if at >= 0:
            return at, len(text)

    return _find_words(value, text)


def _find_words(value: str, text: str) -> tuple[int, int]:
    words = [re.escape(word) for word in text.split()]
    if not words:
        return -1, 0

    match = re.search(r"\s+".join(words), value, re.I)
    if match is None:
        return -1, 0

    return match.start(), match.end() - match.start()


def utf16_range(value: str, start: int, length: int) -> tuple[int, int]:
    """Convert a character span to (location, length) in UTF-16 code units."""
    location = len(value[:start].encode("utf-16-le")) // 2
    units = len(value[start:start + length].encode("utf-16-le")) // 2

    return location, units


def is_selection_matching(value: str, span: tuple[int, int], selected: object) -> bool:
    """Whether `selected` is the text at `span`, ignoring differences in whitespace runs."""
    if not isinstance(selected, str):
        return False

    start, length = span
    expected = " ".join(value[start:start + length].split())

    return " ".join(selected.split()) == expected
