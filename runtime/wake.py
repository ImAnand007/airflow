from __future__ import annotations

import os

import yaml

from . import lang as L


class Wake:
    """The wake phrase at the start of a sentence, and the command that follows it.

    The comparison is folded (`runtime/lang.fold`) so the recogniser's spelling and accents do
    not matter, but the command comes back with its original spelling, ready for the rules. A
    phrase has to end at a word boundary ("che" is not the wake in "chequeá"). Every language's
    phrases are tried whatever language was detected: on three words the detected language is
    often wrong, and the phrase is what tells us the sentence is for the agent at all.
    """

    def __init__(self, phrases: dict[str, list[str]] | None = None):
        source = _pack_wake() if phrases is None else phrases
        self._phrases = {str(k): [str(p) for p in v]
                         for k, v in (source or {}).items() if isinstance(v, list) and v}

    def strip(self, text: str, lang: str) -> str | None:
        """The command after the wake phrase, "" when only the phrase was heard, else None."""
        phrases = self._every_phrase()
        if not phrases:
            return None
        folded, where = _fold_with_map(text)
        start = next((i for i, c in enumerate(folded) if c.isalnum()), None)
        if start is None:
            return None
        for phrase in sorted(phrases, key=lambda p: len(L.fold(str(p)).strip()), reverse=True):
            folded_phrase = L.fold(str(phrase)).strip()
            if not folded_phrase:
                continue
            end = start + len(folded_phrase)
            if folded[start:end] != folded_phrase:
                continue
            if end < len(folded) and folded[end].isalnum():
                continue
            rest = text[where[end - 1] + 1:]
            cut = next((i for i, c in enumerate(rest) if c.isalnum()), len(rest))
            return rest[cut:]
        return None

    def _every_phrase(self) -> list[str]:
        out: list[str] = []
        for phrases in self._phrases.values():
            out.extend(p for p in phrases if p not in out)
        return out


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """The folded text and, for every folded character, the index it came from in `text`.

    Folding can change the number of characters ("á" -> "a"), so the map is what lets `strip`
    cut the original string after a phrase matched on the folded one.
    """
    chars: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        for c in L.fold(ch):
            chars.append(c)
            where.append(i)
    return "".join(chars), where


def _pack_wake() -> dict[str, list[str]]:
    """Every pack's `wake` list. Read raw, because `LangPack` keeps only the fields it knows."""
    out: dict[str, list[str]] = {}
    for code in L.available():
        path = os.path.join(L.LANG_DIR, f"{code}.yaml")
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except OSError:
            continue
        phrases = data.get("wake")
        if isinstance(phrases, list) and phrases:
            out[code] = [str(p) for p in phrases]
    return out
