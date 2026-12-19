from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import cache

from . import keys, layout
from . import lang as L
from .actions import Action
from .axtree import Element, Snapshot, is_secure_subrole
from .risklabels import is_protected, label_risk, matches
from .safety import normalized_keys

COPY_REFUSAL = "a secure or credential field is never copied"
_LABEL_ATTRIBUTES = ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")
_CLIPBOARD_KEYS = frozenset({"c", "x"})
_CLIPBOARD_KEYCODES = frozenset({layout.KEYCODES[key] for key in _CLIPBOARD_KEYS})
_CLIPBOARD_MODIFIERS = frozenset({"cmd"})
_MODIFIER_ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl"}
_CLIPBOARD_SHORTCUTS = frozenset({"cmd+c", "cmd+x"})
_CLIPBOARD_VERBS = frozenset({"copy", "copy_page"})
_ELEMENT_VERBS = frozenset({"press", "open", "menu"})
_ACTIVATION_KEYS = frozenset({"enter", "space"})
_MENU_SEPARATOR = re.compile(r"\s*>\s*")


def _canonical_modifiers(modifiers: Iterable[str]) -> frozenset[str]:
    return frozenset(_MODIFIER_ALIASES.get(modifier, modifier) for modifier in modifiers)


def _resolve_clipboard_character(character: str) -> layout.Stroke | None:
    if character in _CLIPBOARD_KEYS:
        return layout.Stroke(layout.KEYCODES[character], ())

    return layout.resolve(character)


def _resolved_clipboard_stroke(combo: str) -> layout.Stroke | None:
    try:
        stroke = keys.resolve_combo(combo, keys.is_hardware_app(), _resolve_clipboard_character)
    except keys.KeyError_:
        return None

    if (_canonical_modifiers(stroke.modifiers) == _CLIPBOARD_MODIFIERS
            and stroke.keycode in _CLIPBOARD_KEYCODES):
        return stroke

    return None


@cache
def _clipboard_labels() -> frozenset[str]:
    labels: set[str] = set()
    for pack in L.all_packs():
        for label in (pack.fast or {}).get("clipboard_labels") or ():
            folded = _normalize(str(label))
            if folded:
                labels.add(folded)

    return frozenset(labels)


def _normalize(text: str) -> str:
    visible = "".join(character for character in text if unicodedata.category(character) != "Cf")
    return L.fold(" ".join(visible.split()))


def _command_name(label: str) -> str:
    return _MENU_SEPARATOR.split(_normalize(label))[-1].strip()


def is_clipboard_label(label: str) -> bool:
    """Whether a label names an explicit Copy or Cut control or menu command."""
    if not label.strip():
        return False

    return _command_name(label) in _clipboard_labels()


def is_clipboard_shortcut(shortcut: str) -> bool:
    """Whether a menu item shortcut is a copy or cut key combination."""
    return bool(shortcut) and normalized_keys(shortcut) in _CLIPBOARD_SHORTCUTS


def is_keyboard_copy(action: Action) -> bool:
    """Whether the action is a shortcut that puts the focused text on the clipboard."""
    if action.verb != "key" or action.text is None:
        return False

    return _resolved_clipboard_stroke(action.text) is not None


def is_clipboard_element(element: Element | None) -> bool:
    """Whether an element is an explicit Copy or Cut control or its accessibility equivalent."""
    if element is None:
        return False

    if is_clipboard_label(element.label):
        return True

    return is_clipboard_shortcut(element.shortcut)


def _is_activation_copy(action: Action, snapshot: Snapshot | None) -> bool:
    if action.verb != "key" or snapshot is None:
        return False

    if normalized_keys(action.text or "") not in _ACTIVATION_KEYS:
        return False

    focused = next((element for element in snapshot.elements if element.focused), None)
    return is_clipboard_element(focused)


def is_copy_action(action: Action, element: Element | None = None,
                   snapshot: Snapshot | None = None) -> bool:
    """Whether the action can copy or cut interface text through the clipboard."""
    if action.verb in _CLIPBOARD_VERBS or is_keyboard_copy(action):
        return True

    if action.verb in _ELEMENT_VERBS:
        return is_clipboard_element(element)

    return _is_activation_copy(action, snapshot)


def is_literal_copy(action: Action) -> bool:
    """Whether the action writes quoted text the command already carries."""
    return action.verb == "copy" and action.text is not None


def is_protected_element(element: Element | None) -> bool:
    """Whether an element is a secure, password or credential control."""
    if element is None:
        return False

    if is_protected(element):
        return True

    return label_risk(element.label) == "credentials"


def _is_credential_label(text: str) -> bool:
    if not text.strip():
        return False

    return matches("password_labels", text) or label_risk(text) == "credentials"


def is_protected_attributes(attributes: Mapping[str, object]) -> bool:
    """Whether live accessibility attributes describe a secure or credential field."""
    role = str(attributes.get("AXRole") or "")
    subrole = str(attributes.get("AXSubrole") or "")
    if is_secure_subrole(role) or is_secure_subrole(subrole):
        return True

    labels = " ".join(str(attributes.get(name) or "") for name in _LABEL_ATTRIBUTES)

    return _is_credential_label(labels)


def has_protected_focus(snapshot: Snapshot | None, target: Element | None = None) -> bool:
    """Whether the snapshot's target or focused controls include a protected field."""
    if is_protected_element(target):
        return True

    if snapshot is None:
        return False

    return any(element.focused and is_protected_element(element) for element in snapshot.elements)
