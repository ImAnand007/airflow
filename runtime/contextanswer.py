from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from . import orientation, privacy, risklabels
from .axtree import safety_rules
from .draftprivacy import is_private_snapshot
from .lang import ROOT, fold
from .snapshot import Element, Snapshot

_DATA_PATH = Path(ROOT, "data", "contextanswer.yaml")
_EDGE_PUNCTUATION = " \t\r\n.,!?;:\u00bf\u00a1\"'()[]{}"
_MENU_KINDS = frozenset({"menu", "menuitem"})
_TEXT_KINDS = frozenset({"heading", "text", "statictext"})
_TEXT_ROLES = frozenset({"AXHeading", "AXStaticText"})
_CONTROL_KINDS = frozenset({
    "button", "link", "textfield", "textarea", "searchfield", "checkbox", "radio", "popup",
    "menubutton", "combobox", "slider", "tab", "disclosure", "switch", "stepper", "colorwell",
    "dockitem", "datefield",
})


@dataclass(frozen=True)
class Limits:
    text_items: int
    control_items: int
    item_characters: int
    answer_characters: int


@dataclass(frozen=True)
class LanguagePhrases:
    requests: dict[str, re.Pattern[str]]
    replies: dict[str, str]
    phrases: dict[str, str]


@dataclass(frozen=True)
class Rules:
    limits: Limits
    languages: dict[str, LanguagePhrases]


@cache
def _rules() -> Rules:
    raw = yaml.safe_load(_DATA_PATH.read_text(encoding="utf-8")) or {}
    limits = raw["limits"]
    languages = {}
    for code, section in raw["languages"].items():
        requests = {intent: re.compile(pattern) for intent, pattern in section["requests"].items()}
        replies = {key: str(value) for key, value in section["replies"].items()}
        phrases = {key: str(value) for key, value in section["phrases"].items()}
        languages[str(code)] = LanguagePhrases(requests, replies, phrases)

    return Rules(Limits(int(limits["text_items"]), int(limits["control_items"]),
                        int(limits["item_characters"]), int(limits["answer_characters"])), languages)


def _normalize(text: str) -> str:
    quoted = text.replace("\u2018", "'").replace("\u2019", "'")
    folded = " ".join(fold(quoted).split())

    return folded.strip(_EDGE_PUNCTUATION)


def _intent(text: str, code: str) -> str:
    language = _rules().languages.get(code)
    if language is None or not isinstance(text, str):
        return ""

    normalized = _normalize(text)
    return next((intent for intent, pattern in language.requests.items() if pattern.fullmatch(normalized)), "")


def matches_request(text: str, code: str) -> bool:
    """Whether the whole request asks to describe the visible screen without acting."""
    return bool(_intent(text, code)) or is_orientation(text, code)


def is_orientation(text: str, code: str) -> bool:
    """Whether the request asks about the active app or window."""
    return isinstance(text, str) and orientation.matches(_normalize(text), code)


def _clean(text: str) -> str:
    characters = [" " if unicodedata.category(character) in ("Cc", "Cf") else character for character in str(text)]

    return " ".join("".join(characters).split())


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text

    return text[:max(0, limit - 3)].rstrip() + "..."


def _field_values(snapshot: Snapshot) -> tuple[str, ...]:
    values = {fold(_clean(element.value)) for element in snapshot.elements if element.value}

    return tuple(sorted((value for value in values if value), key=len, reverse=True))


def _contains_value(candidate: str, values: tuple[str, ...]) -> bool:
    return any(candidate == value or (len(value) >= 4 and value in candidate) for value in values)


def _is_terminal_snapshot(snapshot: Snapshot) -> bool:
    app = snapshot.app or {}
    bundle = str(app.get("bundle_id") or "").casefold()
    terminals = {str(name).casefold() for name in safety_rules().get("terminal_bundles") or ()}
    if bundle in terminals:
        return True

    if risklabels.matches("terminal_words", str(app.get("name") or "")):
        return True

    if risklabels.matches("terminal_words", snapshot.window or ""):
        return True

    return any(
        element.kind not in _MENU_KINDS and element.region != "context" and not element.offscreen
        and risklabels.is_terminal(element)
        for element in snapshot.elements
    )


def _is_on_screen(element: Element) -> bool:
    if element.offscreen or element.region == "context":
        return False

    return element.kind not in _MENU_KINDS and not element.role.startswith("AXMenu")


def _has_sensitive_visible_content(snapshot: Snapshot) -> bool:
    app = snapshot.app or {}
    if privacy.is_sensitive_text(str(app.get("name") or "")):
        return True

    if privacy.is_sensitive_text(str(snapshot.window or "")):
        return True

    visible = [element for element in snapshot.elements if _is_on_screen(element)]
    if any(risklabels.is_protected(element) for element in visible):
        return True

    labels = [*snapshot.texts, *(element.label for element in visible)]

    return privacy.is_sensitive_text("\n".join(labels))


def _is_safe_snapshot(snapshot: Snapshot | None) -> bool:
    if snapshot is None or not isinstance(snapshot.app, dict):
        return False

    if snapshot.scope or snapshot.dialog or snapshot.context_menu:
        return False

    name = snapshot.app.get("name")
    if not isinstance(name, str) or not name.strip():
        return False

    if not isinstance(snapshot.stats, dict) or snapshot.stats.get("error"):
        return False

    if is_private_snapshot(snapshot) or _has_sensitive_visible_content(snapshot):
        return False

    return not _is_terminal_snapshot(snapshot)


def _is_visible(element: Element) -> bool:
    if element.seen or element.secure or not _is_on_screen(element) or element.kind == "securefield":
        return False

    return not risklabels.is_protected(element) and not risklabels.is_terminal(element)


def _collect(candidates: Iterable[str], values: tuple[str, ...], limit: int) -> list[str]:
    item_limit = _rules().limits.item_characters
    selected: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        cleaned = _clean(candidate)
        key = fold(cleaned)
        if not cleaned or key in seen or not any(character.isalnum() for character in cleaned):
            continue

        if _contains_value(key, values):
            continue

        seen.add(key)
        selected.append(_clip(cleaned, item_limit))
        if len(selected) >= limit:
            break

    return selected


def _visible_texts(snapshot: Snapshot, values: tuple[str, ...]) -> list[str]:
    candidates = list(snapshot.texts)
    candidates.extend(
        element.label for element in snapshot.elements
        if _is_visible(element) and (element.kind in _TEXT_KINDS or element.role in _TEXT_ROLES)
    )

    return _collect(candidates, values, _rules().limits.text_items)


def _visible_controls(snapshot: Snapshot, values: tuple[str, ...]) -> list[str]:
    candidates = [
        element.label for element in snapshot.elements
        if _is_visible(element) and element.kind in _CONTROL_KINDS
    ]

    return _collect(candidates, values, _rules().limits.control_items)


def _join(items: list[str], language: LanguagePhrases) -> str:
    return language.phrases["separator"].join(items)


def _screen_answer(language: LanguagePhrases, snapshot: Snapshot, texts: list[str],
                   controls: list[str], values: tuple[str, ...]) -> str:
    app_name = _clean(str(snapshot.app.get("name") or ""))
    window = _clean(snapshot.window or "")
    if _contains_value(fold(window), values):
        window = ""

    heading = (language.phrases["heading_with_window"].format(app=app_name, window=window)
               if window else app_name)
    sections = [language.phrases["screen"].format(summary=heading)]
    if texts:
        sections.append(language.phrases["text_section"].format(items=_join(texts, language)))

    if controls:
        sections.append(language.phrases["controls_section"].format(items=_join(controls, language)))

    return _clip(" ".join(sections), _rules().limits.answer_characters)


def _location(code: str, snapshot: Snapshot | None) -> str:
    if not _is_safe_snapshot(snapshot):
        return orientation.describe(code, "", "")

    limit = _rules().limits.item_characters
    values = _field_values(snapshot)
    name, title = _clean(snapshot.app["name"]), _clean(snapshot.window or "")
    if _contains_value(fold(name), values):
        return orientation.describe(code, "", "")
    if _contains_value(fold(title), values) or "://" in title:
        title = ""

    return orientation.describe(code, _clip(name, limit), _clip(title, limit))


def answer(text: str, code: str, snapshot: Snapshot | None, *, inferred: bool = False) -> str:
    """Describe safe visible content or the active window, without taking any action."""
    if inferred or is_orientation(text, code):
        return _location(code, snapshot)

    language = _rules().languages.get(code) or _rules().languages["en"]
    intent = _intent(text, code)
    if not intent:
        return language.replies["unsupported"]

    if not _is_safe_snapshot(snapshot):
        return language.replies["unavailable"]

    values = _field_values(snapshot)
    texts = _visible_texts(snapshot, values)
    controls = _visible_controls(snapshot, values)
    answer_limit = _rules().limits.answer_characters
    if intent == "controls":
        if not controls:
            return language.replies["no_controls"]

        return _clip(language.phrases["controls_section"].format(items=_join(controls, language)), answer_limit)

    if intent == "text":
        if not texts:
            return language.replies["no_text"]

        return _clip(language.phrases["text_section"].format(items=_join(texts, language)), answer_limit)

    if not texts and not controls:
        return language.replies["unavailable"]

    return _screen_answer(language, snapshot, texts, controls, values)
