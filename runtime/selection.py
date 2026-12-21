from __future__ import annotations

import re
import unicodedata

from .lang import fold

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
    """Why a selection failed: how much the field holds, never any of the text in it."""
    return f"that text is not in it; the field holds {len(value)} characters"


def page_absent_detail(window_texts: list[str], text: str) -> str:
    """Why a selection with no element failed, and the route that works: copy the words.

    Args:
        window_texts: The visible texts the window was read with.
        text: The words that were asked for.

    Returns:
        A detail pointing at `copy`, saying whether the words are on screen as written.
    """
    words = " ".join(text.split())
    if _words_on_screen(window_texts, words):
        return f'the words are on the page, not in a field; take them with copy "{words}"'

    return f'the words are not on screen as written; take text from the page with copy "{words}"'


def _words_on_screen(window_texts: list[str], text: str) -> bool:
    if not text:
        return False

    return any(find_text(label, text)[0] >= 0 for label in window_texts)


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


def describe_selection_problem(handle: object | None, focused_chain: list[object], is_matching: bool) -> str:
    """What is wrong with the selection just made, empty when the next key acts on it.

    Args:
        handle: The text the words were selected in.
        focused_chain: The app's own focused element and the elements it is inside, empty when
            the app did not say where its focus is.
        is_matching: Whether the selection reads back as the words that were asked for.

    Returns:
        The reason to fail with, or an empty string when the selection is ready.
    """
    if handle is None or handle not in focused_chain:
        return "the keyboard is not in that text, so the next key would act elsewhere"

    if not is_matching:
        return "the selection did not take"

    return ""
