from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cache

from ..lang import WORD_PATTERN, document, fold
from ..phrases import PhraseIndex

_TOKEN = re.compile(WORD_PATTERN)


def _words(text: str) -> list[str]:
    return [fold(token) for token in _TOKEN.findall(text)]


def _phrases(items: Iterable[object] | None) -> PhraseIndex:
    phrases = {tuple(_words(str(item))) for item in items or []}
    return PhraseIndex(sorted((phrase for phrase in phrases if phrase), key=len, reverse=True))


@cache
def _index(lang: str) -> tuple[PhraseIndex, PhraseIndex]:
    """The question openers and the courtesy fillers of one language."""
    pack = document(lang)
    openers = _phrases((pack.get("guide") or {}).get("openers"))
    fillers = _phrases((pack.get("fast") or {}).get("fillers"))
    return openers, fillers


def is_guide_request(text: str, lang: str) -> bool:
    """Whether the words open a request to be shown how something is done."""
    openers, fillers = _index(lang)
    tokens = _words(text)
    start = 0
    while start < len(tokens) and (width := fillers.width_at(tokens, start)):
        start += width
    return openers.width_at(tokens, start) > 0
