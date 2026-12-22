from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import cache

from . import lang, strictness
from .axtree import Element, is_secure_subrole, safety_rules

_CONTEXT_KEYS = (
    "trash_names", "installation_folders", "search_labels", "checkout_words", "commit_labels", "password_labels",
    "message_labels",
)


def _pattern(words: set[str]) -> re.Pattern[str]:
    alternatives = "|".join(sorted(map(re.escape, words), key=len, reverse=True))
    return re.compile(r"(?<!\w)(?:" + alternatives + r")(?!\w)")


@cache
def _labels() -> dict[str, str]:
    labels: dict[str, str] = {}
    for pack in lang.all_packs():
        for label, phrases in pack.risk_labels.items():
            kind = "credentials" if label == "account" else label
            labels.update((_normalized(phrase), kind) for phrase in phrases)

    return labels


@cache
def _label_pattern() -> re.Pattern[str]:
    return _pattern(set(_labels()))


@cache
def _context() -> dict[str, re.Pattern[str]]:
    words: dict[str, set[str]] = {key: set() for key in _CONTEXT_KEYS}
    for code in lang.available():
        pack = lang.document(code)
        for key in _CONTEXT_KEYS:
            words[key].update(lang.fold(str(entry)) for entry in pack.get(key, ()))

    words["terminal_words"] = {lang.fold(word) for word in safety_rules()["terminal_words"]}
    return {key: _pattern(phrases) for key, phrases in words.items() if phrases}


def matches(key: str, text: str) -> bool:
    """Match a context label in any interface language."""
    return bool(text and _context()[key].search(_normalized(text)))


def _normalized(text: str) -> str:
    visible = "".join(character for character in text if unicodedata.category(character) != "Cf")

    return lang.fold(" ".join(visible.split()))


_VAULT_PLACEHOLDER = re.compile(r"\{(?:me\.[A-Za-z0-9_]+|secret\.\d+)\}")
_HIDDEN_VALUE = "***"


def mask_command(text: str) -> str:
    """Keep a typed command legible while hiding any vault-backed value it would fill."""
    return _VAULT_PLACEHOLDER.sub(_HIDDEN_VALUE, text)


def writes_a_document(field: Element, elements: Iterable[Element]) -> bool:
    """Whether a text area is a document or a sheet, where Enter breaks a line or changes cell, and not a message."""
    if strictness.is_strict() or field.kind != "textarea" or matches("message_labels", field.label):
        return False

    return not any(element.enabled and element.kind != "menu" and label_risk(element.label) == "send"
                   for element in elements)


def is_trash(label: str) -> bool:
    """Distinguish the trash itself from a folder that mentions it."""
    return bool(_context()["trash_names"].fullmatch(_normalized(label)))


@cache
def _exact_labels() -> dict[str, str]:
    names: dict[str, str] = {}
    for code in lang.available():
        for kind, labels in lang.document(code).get("exact_risk_labels", {}).items():
            names.update((_normalized(label), kind) for label in labels)

    return names


def label_risk(label: str) -> str | None:
    """Identify risky effects by their control label across all packs."""
    folded = _normalized(label)
    labels = _labels()
    if folded in labels:
        return labels[folded]

    context = _context()
    if context["commit_labels"].search(folded) and context["checkout_words"].search(folded):
        return "pay"

    match = _label_pattern().search(folded)
    return labels[match.group()] if match else _exact_labels().get(folded.rstrip(".!?…").rstrip())


def is_terminal(element: Element | None) -> bool:
    """Recognize an embedded terminal independently of its enclosing app."""
    if element is None:
        return False

    names = element.label, element.role, element.subrole, element.kind, getattr(element, "role_description", "")
    return matches("terminal_words", " ".join(name for name in names if name))


def is_protected(element: Element) -> bool:
    """Detect protected fields even when the accessibility metadata is incomplete."""
    return (
        element.secure or element.kind == "securefield" or is_secure_subrole(element.role)
        or is_secure_subrole(element.subrole) or matches("password_labels", element.label)
    )
