from __future__ import annotations

import re

from .lang import fold

FIELD_HINT_CHARS = 40


def find_text(value: str, text: str) -> tuple[int, int]:
    """Locate `text` in `value` as (start, length) in characters, or (-1, 0) when absent.

    Exact matches come first, then case-insensitive matches, then matches that ignore case,
    accents and any run of whitespace between the words.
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


def absent_detail(value: str) -> str:
    """Why a selection failed, with the first words of the field so the caller can correct itself."""
    opening = " ".join(value.split())[:FIELD_HINT_CHARS].replace('"', "'")

    return f'that text is not in it; the field begins "{opening}"'


def _find_words(value: str, text: str) -> tuple[int, int]:
    words = [re.escape(word) for word in fold(text).split()]
    if not words:
        return -1, 0

    folded, origin = _folded(value)
    match = re.search(r"\s+".join(words), folded)
    if match is None:
        return -1, 0

    start = origin[match.start()]

    return start, origin[match.end() - 1] + 1 - start


def _folded(value: str) -> tuple[str, list[int]]:
    """The folded value and, for every folded character, the index it came from.

    Folding can change the length (a ligature becomes two letters), so a position in the folded
    text cannot be used directly on the original: this map translates it back.
    """
    chars: list[str] = []
    origin: list[int] = []
    for index, character in enumerate(value):
        for piece in fold(character):
            chars.append(piece)
            origin.append(index)

    return "".join(chars), origin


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
