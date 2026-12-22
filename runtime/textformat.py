from __future__ import annotations

from functools import lru_cache

from .lang import available, document, fold
from .world.phrasing import naming_words, spoken


def names_its_text(request: str, code: str) -> bool:
    """Whether a request says which text a format is for: "make the title bold", and not "turn on bold"."""
    named = naming_words(tuple(word.folded for word in spoken(request)), code)
    formats = _listed(code, "names")
    if formats.isdisjoint(named):
        return False

    first, *others = named
    return any(word not in formats and word not in _listed(code, "beside") for word in others)


@lru_cache(maxsize=128)
def _listed(code: str, name: str) -> frozenset[str]:
    pack = document(code) if code in available() else {}
    formats = (pack.get("fast") or {}).get("text_formats") or {}

    return frozenset(map(fold, formats.get(name) or ()))
