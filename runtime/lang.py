"""Language packs: everything language-specific is data in data/lang/<code>.yaml.

The logic only ever sees a language code. Adding a language is adding a file there.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANG_DIR = os.path.join(ROOT, "data", "lang")


def fold(s: str) -> str:
    """Case- and accent-insensitive form for matching words ("Sí" == "si")."""
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


@dataclass
class LangPack:
    code: str
    name: str
    stt: dict
    confirm: dict
    risk_labels: dict = field(default_factory=dict)
    fast: dict = field(default_factory=dict)
    stop_phrases: list = field(default_factory=list)

    def question(self, risk: str, what: str) -> str:
        qs = self.confirm.get("questions", {})
        return (qs.get(risk) or qs.get("model") or "{what}").format(what=what)

    def answer(self, text: str) -> bool | None:
        """True / False when the text is one of the pack's yes / no phrases, else None."""
        toks = re.findall(r"\w+", fold(text))
        for value, key in ((False, "no"), (True, "yes")):
            for phrase in self.confirm.get(key, []):
                p = re.findall(r"\w+", fold(str(phrase)))
                if p and (toks[:len(p)] == p or toks[-len(p):] == p):
                    return value
        return None


def available() -> list[str]:
    return sorted(f[:-5] for f in os.listdir(LANG_DIR) if f.endswith(".yaml"))


@lru_cache(maxsize=None)
def load(code: str) -> LangPack:
    path = os.path.join(LANG_DIR, f"{code}.yaml")
    if not os.path.exists(path):
        raise KeyError(f"no language pack for {code!r}; available: {available()}")
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    return LangPack(code=d["code"], name=d.get("name", code), stt=d["stt"], confirm=d.get("confirm", {}),
                    risk_labels=d.get("risk_labels", {}), fast=d.get("fast", {}),
                    stop_phrases=[str(phrase) for phrase in d.get("stop_phrases") or []])


def all_packs() -> list[LangPack]:
    return [load(c) for c in available()]
