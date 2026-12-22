from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from .limits import CUT, MOST_OF_THEM, SEPARATOR, SHORTEST_CUT, TELLING_LETTERS
from .outline import Word


def set_apart(found: Sequence[Sequence[Word]], name: str, *, is_text_needed: bool) -> list[list[str]]:
    """What each item says that the others with a control of this name do not all say.

    Args:
        found: The words around each of the controls.
        name: The name they share.
        is_text_needed: Whether an item that is told only by the names of its other controls is left without words.

    Returns:
        For each control, the texts of its item in reading order, without what the name itself says.
    """
    texts = [dict.fromkeys(word.text for word in words) for words in found]
    names = {word.text for words in found for word in words if word.is_name}
    held = Counter(text for item in texts for text in item)
    common = {text for text, times in held.items() if _is_common(times, len(found), text in names)}

    items = [_without_repeats([text for text in item if text not in common], names, name) for item in texts]

    return [item if not is_text_needed or any(is_telling(text) and text not in names for text in item) else []
            for item in items]


def first_words(texts: Sequence[str]) -> list[str]:
    """The texts of an item that have a word in them, or its figures when none has."""
    return [text for text in texts if is_telling(text)] or [text for text in texts if _has_a_sign(text)]


def is_telling(text: str) -> bool:
    """Whether a text has a word in it, and not only a figure, a mark or some initials."""
    letters = [character for character in text if character.isalpha()]

    return len(letters) >= TELLING_LETTERS or any(not letter.isascii() for letter in letters)


def rarest_first(items: Sequence[Sequence[str]]) -> list[list[str]]:
    """The texts of items that read the same at first, their figures too, with what only one of them says at the front."""
    held = Counter(text for item in items for text in item)

    return [sorted(filter(_has_a_sign, item), key=lambda text: held[text]) for item in items]


def fitted(texts: Sequence[str], most: int) -> str:
    """As many of the texts as fit, the last one cut at a word."""
    shown: list[str] = []
    for text in texts:
        room = most - sum(len(earlier) + len(SEPARATOR) for earlier in shown)
        if len(text) <= room:
            shown.append(text)
            continue

        if room >= SHORTEST_CUT:
            shown.append(_cut(text, room))
        break

    return SEPARATOR.join(shown)


def _has_a_sign(text: str) -> bool:
    return any(map(str.isalnum, text))


def _is_common(times: int, items: int, is_name: bool) -> bool:
    return times > 1 and (times == items or is_name and times >= items * MOST_OF_THEM)


def _without_repeats(texts: list[str], names: set[str], name: str) -> list[str]:
    """Leave out what the name already says, and the names of other controls that only repeat it with more words."""
    said = [text for text in (name, *texts) if is_telling(text)]

    return [text for text in texts
            if text not in name and not (text in names and any(text != other and other in text for other in said))]


def _cut(text: str, most: int) -> str:
    kept = text[:most - len(CUT)]
    if not text[len(kept)].isspace():
        kept = kept.rpartition(" ")[0] or kept

    return kept.rstrip() + CUT
