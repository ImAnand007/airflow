from __future__ import annotations

import re
from functools import cache

from ..lang import WORD_PATTERN, document, fold
from ..phrases import PhraseIndex
from .schema import MAX_NAME_CHARACTERS

SAVE = "save"
RUN = "run"

_TOKEN = re.compile(WORD_PATTERN)


def save_request(text: str, lang: str) -> str | None:
    """The name from a sentence that saves the task just finished, or None.

    Args:
        text: What the user said, for example "guardá esto como comprar café".
        lang: The language its phrases are read from.

    Returns:
        The folded name, or None when the sentence is not a save.
    """
    return _name(text, lang, SAVE)


def run_request(text: str, lang: str) -> str | None:
    """The name from a sentence that runs a saved routine, or None.

    Args:
        text: What the user said, for example "ejecutá comprar café".
        lang: The language its phrases are read from.

    Returns:
        The folded name, or None when the sentence is not a run.
    """
    return _name(text, lang, RUN)


def _name(text: str, lang: str, kind: str) -> str | None:
    try:
        tokens = _tokens(text)
        start = _after_fillers(tokens, lang)
        width = _phrases(lang, kind).width_at(tokens, start)
    except KeyError:
        return None
    if not width:
        return None
    name = " ".join(tokens[start + width:])
    if not name or len(name) > MAX_NAME_CHARACTERS:
        return None
    return name


def _tokens(text: str) -> list[str]:
    return [fold(token) for token in _TOKEN.findall(text)]


def _after_fillers(tokens: list[str], lang: str) -> int:
    fillers = _fillers(lang)
    start = 0
    while start < len(tokens) and (width := fillers.width_at(tokens, start)):
        start += width
    return start


@cache
def _phrases(lang: str, kind: str) -> PhraseIndex:
    block = document(lang).get("routines")
    phrases = block.get(kind) if isinstance(block, dict) else None
    return _index(phrases)


@cache
def _fillers(lang: str) -> PhraseIndex:
    fast = document(lang).get("fast")
    phrases = fast.get("fillers") if isinstance(fast, dict) else None
    return _index(phrases)


def _index(phrases: object) -> PhraseIndex:
    items = phrases if isinstance(phrases, list) else []
    folded = {tuple(_tokens(str(item))) for item in items}
    return PhraseIndex(sorted((phrase for phrase in folded if phrase), key=len, reverse=True))
