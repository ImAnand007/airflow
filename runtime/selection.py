from __future__ import annotations

import re
import unicodedata

from .lang import fold

FIELD_HINT_CHARS = 40

# Characters that continue the character before them: an accent, a variation selector or the
# zero-width joiner of a composed emoji. A match must never stop in the middle of one.
CLUSTER_MARKS = frozenset({"\ufe0e", "\ufe0f"})
ZERO_WIDTH_JOINER = "\u200d"


def find_text(value: str, text: str) -> tuple[int, int]:
    """Locate `text` in `value` as (start, length) in characters, or (-1, 0) when absent.

    Exact matches come first, then case-insensitive matches, then matches that ignore case,
    accents and any run of whitespace between the words.
    """
    at = value.find(text)
    if at >= 0:
        return _span(value, at, len(text))

    lowered, wanted = value.lower(), text.lower()
    if len(lowered) == len(value) and len(wanted) == len(text):
        at = lowered.find(wanted)
        if at >= 0:
            return _span(value, at, len(text))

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
    end = _cluster_end(value, origin[match.end() - 1] + 1)

    return start, end - start


def _span(value: str, at: int, length: int) -> tuple[int, int]:
    """A match of `length` characters at `at`, widened to cover the last character whole."""
    return at, _cluster_end(value, at + length) - at


def _cluster_end(value: str, end: int) -> int:
    """Where the character before `end` finishes: its accents, selectors and joiners included."""
    while end < len(value):
        character = value[end]
        if unicodedata.combining(character) or character in CLUSTER_MARKS:
            end += 1
        elif character == ZERO_WIDTH_JOINER and end + 1 < len(value):
            end += 2
        else:
            break

    return end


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
