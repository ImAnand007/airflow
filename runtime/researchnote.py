from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache

import yaml

from .actions import Action
from .lang import ROOT, fold
from .draftprivacy import is_browser_bundle
from .risklabels import is_protected, is_terminal
from .snapshot import Element, Snapshot

DATA_PATH = os.path.join(ROOT, "data", "researchnote.yaml")
TITLE_MIN_WORDS = 6
TITLE_MIN_CHARS = 35
_TEXT_ROLES = frozenset({"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"})
_RETRY_KEYS = (
    "create_first", "source_required", "wrong_field", "title_only", "ungrounded_numbers", "key_in_notes",
    "new_note_blocked", "finish_no_source", "finish_no_notes", "finish_unverified", "blocked_action",
)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "ʹ": "'", "`": "'", "´": "'"})
_PUNCTUATION = re.compile(r"[^a-z0-9']+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+")


@dataclass(frozen=True)
class _Pack:
    notes_apps: frozenset[str]
    destination: re.Pattern[str]
    new_note: re.Pattern[str]
    web_search: tuple[re.Pattern[str], ...]
    note_write: tuple[re.Pattern[str], ...]
    reject: tuple[re.Pattern[str], ...]
    end_keys: frozenset[str]
    new_keys: frozenset[str]
    messages: dict[str, str]


def _normalize(text: str) -> str:
    return " ".join(_PUNCTUATION.sub(" ", fold(text).translate(_APOSTROPHES)).split())


def _required_text(section: Mapping[str, object], key: str, label: str) -> str:
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"researchnote {label}.{key} must be a nonempty string")
    return value


def _text_list(section: Mapping[str, object], key: str, label: str) -> list[str]:
    values = section.get(key)
    if not isinstance(values, list) or not values or not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError(f"researchnote {label}.{key} must be a nonempty list of strings")
    return [str(value) for value in values]


def _compile(pattern: str, label: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern)
    except re.error as error:
        raise ValueError(f"researchnote {label} has an invalid pattern: {error}") from error


def _regex_list(section: Mapping[str, object], key: str, label: str) -> tuple[re.Pattern[str], ...]:
    return tuple(_compile(pattern, f"{label}.{key}") for pattern in _text_list(section, key, label))


def _key_set(section: Mapping[str, object], group: str, code: str) -> frozenset[str]:
    keys = section.get("keys")
    if not isinstance(keys, Mapping):
        raise ValueError(f"researchnote {code}.keys must be a mapping")
    return frozenset(value.strip().lower().replace(" ", "") for value in _text_list(keys, group, f"{code}.keys"))


def _pack_from_raw(section: Mapping[str, object], code: str) -> _Pack:
    apps = frozenset(_normalize(value) for value in _text_list(section, "notes_apps", code))
    reject = (
        _regex_list(section, "notes_search", code) + _regex_list(section, "advice", code)
        + _regex_list(section, "negation", code)
    )
    retries = section.get("retries")
    if not isinstance(retries, Mapping) or set(retries) != set(_RETRY_KEYS):
        raise ValueError(f"researchnote {code}.retries must define exactly {', '.join(_RETRY_KEYS)}")
    messages = {key: _required_text(retries, key, f"{code}.retries") for key in _RETRY_KEYS}
    messages.update({key: _required_text(section, key, code) for key in ("unavailable", "hint", "hint_notes", "failure")})
    return _Pack(
        notes_apps=apps,
        destination=_compile(_required_text(section, "destination", code), f"{code}.destination"),
        new_note=_compile(_required_text(section, "new_note", code), f"{code}.new_note"),
        web_search=_regex_list(section, "web_search", code),
        note_write=_regex_list(section, "note_write", code),
        reject=reject,
        end_keys=_key_set(section, "end", code),
        new_keys=_key_set(section, "new", code),
        messages=messages,
    )


@lru_cache(maxsize=1)
def _packs() -> dict[str, _Pack]:
    with open(DATA_PATH, encoding="utf-8") as stream:
        raw = yaml.safe_load(stream)
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError("researchnote data must hold language packs")
    packs: dict[str, _Pack] = {}
    for code, section in raw.items():
        if not isinstance(code, str) or not isinstance(section, Mapping):
            raise ValueError("researchnote data must map language codes to mappings")
        packs[code] = _pack_from_raw(section, code)
    return packs


def matches_request(text: str, code: str) -> bool:
    """Whether the request clearly combines web search or research and writing a note."""
    if not isinstance(text, str) or not text.strip():
        return False
    pack = _packs().get(code)
    if pack is None:
        return False
    if any(re.search(rf"\b{re.escape(name)}\.\w+\b", fold(text)) for name in pack.notes_apps):
        return False
    normalized = _normalize(text)
    if not normalized or any(pattern.search(normalized) for pattern in pack.reject):
        return False
    return (any(pattern.search(normalized) for pattern in pack.web_search)
            and any(pattern.search(normalized) for pattern in pack.note_write))


def unavailable(code: str) -> str:
    """Describe what the planner needs to research a note."""
    return _packs()[code].messages["unavailable"]


def _is_safe_editor(element: Element | None) -> bool:
    if element is None or element.role != "AXTextArea":
        return False
    if element.secure or element.kind == "securefield" or not element.enabled or element.seen or element.offscreen:
        return False
    return not (element.in_web or is_protected(element) or is_terminal(element))


def _focused_editor(snapshot: Snapshot, target: int | None) -> Element | None:
    if target is not None:
        element = snapshot.get(target)
        return element if element is not None and element.focused and _is_safe_editor(element) else None
    focused = [element for element in snapshot.elements if element.focused]
    editors = [element for element in focused if _is_safe_editor(element)]
    if len(editors) != 1:
        return None
    if any(element.role in _TEXT_ROLES and element is not editors[0] for element in focused):
        return None
    return editors[0]


def _numbers(text: str) -> set[str]:
    return {number.replace(",", "") if _THOUSANDS.fullmatch(number) else number
            for number in _NUMBER.findall(fold(text))}


class ResearchNote:
    def __init__(self, code: str, request_text: str = "") -> None:
        pack = _packs().get(code)
        if pack is None:
            raise KeyError(f"no research note pack for {code!r}; available: {sorted(_packs())}")
        self._pack = pack
        self.code = code
        self._source_rows: list[str] = []
        self._has_source = False
        self._created = False
        normalized = _normalize(request_text)
        match = pack.destination.search(normalized)
        name = match["name"] if match else ""
        self._destinations = frozenset({name}) if name and name not in pack.notes_apps else pack.notes_apps
        self._wants_new_note = bool(normalized and self._pack.new_note.search(normalized))

    def _is_destination(self, snapshot: Snapshot | None) -> bool:
        if not snapshot or snapshot.scope or snapshot.dialog or snapshot.context_menu:
            return False
        app = snapshot.app or {}
        bundle = app.get("bundle_id")
        return bool(bundle and not is_browser_bundle(bundle) and _normalize(app.get("name") or "") in self._destinations)

    def read(self, rows: list[str]) -> None:
        """Remember nonempty source text rows for grounding the note body."""
        for row in rows or ():
            if not isinstance(row, str) or not row.strip():
                continue
            self._source_rows.append(row.strip())
            self._has_source = True

    def hint(self, snapshot: Snapshot) -> str:
        """Return a short trusted planner instruction for reading a source and writing a note."""
        if self._is_destination(snapshot) and self._has_source:
            return self._pack.messages["hint_notes"]
        return self._pack.messages["hint"]

    def retry(self, action: Action, snapshot: Snapshot) -> str:
        """Return an empty string when the action is allowed, else a trusted correction."""
        if action.verb in ("done", "answer"):
            return self._finish_retry(snapshot)
        if self._is_destination(snapshot) and action.verb not in ("open_url", "open_app", "focus", "type", "key", "wait"):
            return self._pack.messages["blocked_action"]
        if action.verb not in ("read", "scroll", "wait", "open_url", "open_app", "focus", "type", "key"):
            return self._pack.messages["blocked_action"]
        if action.verb == "open_app" and _normalize(action.text or "") not in self._destinations:
            return self._pack.messages["blocked_action"]
        if action.verb == "focus" and not self._is_destination(snapshot):
            return self._pack.messages["blocked_action"]
        if action.verb == "key":
            return self._key_retry(action, snapshot)
        if action.verb == "open_app":
            return "" if self._has_source else self._pack.messages["source_required"]
        if action.verb == "focus":
            return self._focus_retry(action, snapshot)
        if action.verb == "type":
            if any(mark in (action.text or "") for mark in ("{", "}")):
                return self._pack.messages["blocked_action"]
            return self._type_retry(action, snapshot)
        return ""

    def prepare(self, action: Action, snapshot: Snapshot) -> Action:
        """Convert literal backslash-n separators into newlines for a validated note body."""
        if action.verb != "type" or self._type_retry(action, snapshot):
            return action
        text = (action.text or "").replace("\\n", "\n")
        editor = _focused_editor(snapshot, action.target)
        existing = editor.value if editor is not None else ""
        if existing.strip() and not existing.endswith(("\n", "\r")) and not text.startswith(("\n", "\r")):
            text = "\n" + text
        return action if text == action.text else replace(action, text=text)

    def applied(self, action: Action) -> None:
        """Allow only one new document shortcut during this request."""
        if action.verb == "key" and (action.text or "").lower() in self._pack.new_keys:
            self._created = True

    def failure(self) -> str:
        """Return the localized actionable partial failure message."""
        return self._pack.messages["failure"]

    def _finish_retry(self, snapshot: Snapshot) -> str:
        if not self._has_source:
            return self._pack.messages["finish_no_source"]
        return self._pack.messages["finish_unverified" if self._is_destination(snapshot) else "finish_no_notes"]

    def _focus_retry(self, action: Action, snapshot: Snapshot) -> str:
        if not self._is_destination(snapshot):
            return ""
        target = snapshot.get(action.target) if action.target is not None else None
        if not _is_safe_editor(target):
            return self._pack.messages["wrong_field"]
        return "" if self._has_source else self._pack.messages["source_required"]

    def _key_retry(self, action: Action, snapshot: Snapshot) -> str:
        if not self._is_destination(snapshot):
            return self._pack.messages["blocked_action"]
        combo = (action.text or "").strip().lower().replace(" ", "")
        if combo in self._pack.new_keys:
            if not self._wants_new_note or self._created:
                return self._pack.messages["new_note_blocked"]
            return "" if self._has_source else self._pack.messages["source_required"]
        if combo in self._pack.end_keys:
            return "" if self._has_source else self._pack.messages["source_required"]
        return self._pack.messages["key_in_notes"]

    def _type_retry(self, action: Action, snapshot: Snapshot) -> str:
        if not self._is_destination(snapshot) or _focused_editor(snapshot, action.target) is None:
            return self._pack.messages["wrong_field"]
        if self._wants_new_note:
            editor = _focused_editor(snapshot, action.target)
            if not self._created or editor.value.strip():
                return self._pack.messages["create_first"]
        body = (action.text or "").replace("\\n", "\n").strip()
        if len(body.split()) < TITLE_MIN_WORDS or len(body) < TITLE_MIN_CHARS:
            return self._pack.messages["title_only"]
        if not self._has_source:
            return self._pack.messages["source_required"]
        source_numbers = _numbers("\n".join(self._source_rows))
        if any(number not in source_numbers for number in _numbers(body)):
            return self._pack.messages["ungrounded_numbers"]
        return ""
