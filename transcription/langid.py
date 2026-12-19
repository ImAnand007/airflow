"""Which language a transcript is in, from each pack's frequent words (data, not code)."""
from __future__ import annotations

import os
import re

import yaml

from runtime.lang import LANG_DIR, available, fold

_WORDS: dict[str, set] = {}


def _words(code: str) -> set:
    """The pack's frequent words, plus every word of its verbs, articles, fillers and conjunctions."""
    if code not in _WORDS:
        with open(os.path.join(LANG_DIR, f"{code}.yaml"), encoding="utf-8") as f:
            d = yaml.safe_load(f)
        words = [str(w) for w in (d.get("langid_words") or [])]
        fast = d.get("fast") or {}
        for key in ("articles", "fillers", "conjunctions", "folder_words"):
            words += [str(w) for w in fast.get(key) or []]
        for verbs in (fast.get("verbs") or {}).values():
            words += [str(w) for w in verbs]
        _WORDS[code] = {t for w in words for t in re.findall(r"\w+", fold(w))}
    return _WORDS[code]


def preferred(candidates: list[str]) -> str:
    """The first of the user's system languages that has a pack (a Spanish-speaking user's short
    command is far more likely Spanish than whatever sorts first)."""
    try:
        from Foundation import NSLocale
        for tag in NSLocale.preferredLanguages():
            code = str(tag).split("-")[0].lower()
            if code in candidates:
                return code
    except Exception:
        pass
    return candidates[0]


def detect(text: str, candidates: list[str] | None = None, default: str = "") -> str:
    cands = candidates or available()
    toks = re.findall(r"\w+", fold(text))
    if not toks:
        return default or preferred(cands)
    scores = {c: sum(t in _words(c) for t in toks) for c in cands}
    best = max(scores, key=scores.get)
    ranked = sorted(scores.values(), reverse=True)
    if ranked[0] == 0 or (len(ranked) > 1 and ranked[0] == ranked[1]):
        return default or preferred(cands)
    return best
