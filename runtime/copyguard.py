from __future__ import annotations

from collections.abc import Iterable, Mapping

from . import keys, layout
from .actions import Action
from .axtree import Element, Snapshot, is_secure_subrole
from .risklabels import is_protected, label_risk, matches

COPY_REFUSAL = "a secure or credential field is never copied"
_LABEL_ATTRIBUTES = ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")
_CLIPBOARD_KEYS = frozenset({"c", "x"})
_CLIPBOARD_KEYCODES = frozenset({layout.KEYCODES[key] for key in _CLIPBOARD_KEYS})
_CLIPBOARD_MODIFIERS = frozenset({"cmd"})
_MODIFIER_ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl"}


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


def is_keyboard_copy(action: Action) -> bool:
    """Whether the action is a shortcut that puts the focused text on the clipboard."""
    if action.verb != "key" or action.text is None:
        return False

    return _resolved_clipboard_stroke(action.text) is not None


def is_copy_action(action: Action) -> bool:
    """Whether the action can copy interface text out through the clipboard."""
    return action.verb == "copy" or is_keyboard_copy(action)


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
