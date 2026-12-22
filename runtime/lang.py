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

# Keep decomposed accents attached to the word without changing offsets in dictated content.
WORD_PATTERN = r"\w[\w\u0300-\u036f]*"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANG_DIR = os.path.join(ROOT, "data", "lang")


def fold(s: str) -> str:
    """Case- and accent-insensitive form for matching words ("Sí" == "si")."""
    if s.isascii():
        return s.casefold()

    s = unicodedata.normalize("NFKD", s.casefold().replace("’", "'"))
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
    stop_names: list = field(default_factory=list)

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


@lru_cache(maxsize=1)
def _codes() -> tuple[str, ...]:
    codes = sorted(name[:-5] for name in os.listdir(LANG_DIR) if name.endswith(".yaml"))

    return tuple(sorted(codes, key=lambda code: not document(code).get("routing_fallback", False)))


def available() -> list[str]:
    """List installed packs, keeping the default routing packs first as fallbacks."""
    return list(_codes())


def told_in(language: str) -> str:
    """The language the person is told things in: the one they chose, or the first pack when it is detected."""
    return available()[0] if language == "auto" else language


def warning_words(code: str, key: str) -> str:
    """A warning in a language, or in English when its pack has none."""
    return _warning(code, key) or _warning("en", key)


def _warning(code: str, key: str) -> str:
    try:
        warnings = document(code).get("warnings") or {}
    except (KeyError, ValueError):
        return ""

    return str(warnings.get(key) or "")


@lru_cache(maxsize=1)
def fallbacks() -> tuple[str, ...]:
    """Languages to try alongside the detected pack on short, ambiguous commands."""
    return tuple(code for code in _codes() if document(code).get("routing_fallback"))


def standalone() -> list[str]:
    """List the languages that ship an individual speech model."""
    return [code for code in _codes() if load(code).stt]


@lru_cache(maxsize=None)
def document(code: str) -> dict[str, object]:
    """Read each bundled language once across all consumers."""
    if not re.fullmatch(r"[a-z]{2,3}", code):
        raise KeyError(f"invalid language code {code!r}")

    path = os.path.join(LANG_DIR, f"{code}.yaml")
    if not os.path.isfile(path):
        raise KeyError(f"no language pack for {code!r}")

    with open(path, encoding="utf-8") as stream:
        pack = yaml.load(stream, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

    if not isinstance(pack, dict) or pack.get("code") != code:
        raise ValueError(f"invalid language pack {code!r}")

    return pack


@lru_cache(maxsize=None)
def load(code: str) -> LangPack:
    """Read the command and safety vocabulary of a bundled language."""
    d = document(code)
    return LangPack(code=d["code"], name=d.get("name", code), stt=d["stt"], confirm=d.get("confirm", {}),
                    risk_labels=d.get("risk_labels", {}), fast=d.get("fast", {}),
                    stop_phrases=[str(phrase) for phrase in d.get("stop_phrases") or []],
                    stop_names=[str(name) for name in d.get("stop_names") or []])


def all_packs() -> list[LangPack]:
    return [load(c) for c in available()]


@lru_cache(maxsize=None)
def risk_words(code: str) -> frozenset[str]:
    """Share single-word risk labels with automatic language detection and negation."""
    labels = load(code).risk_labels
    phrases = (phrase for kind in ("send", "delete", "pay") for phrase in labels.get(kind, ()))
    return frozenset(fold(phrase) for phrase in phrases if phrase.isalpha())
