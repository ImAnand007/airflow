from __future__ import annotations

from collections.abc import Mapping

from . import clipboard_shortcuts
from .actions import Action
from .axtree import context_menu_owner, is_context_menu_noted, is_secure_subrole
from .risklabels import is_protected, label_risk, matches
from .scope import CONTEXT_MENU
from .snapshot import Element, Snapshot

COPY_REFUSAL = "a secure or credential field is never copied"
_LABEL_ATTRIBUTES = ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")
_CLIPBOARD_KEYS = frozenset({"c", "x"})
_CLIPBOARD_LABEL_KEY = "clipboard_labels"
_CLIPBOARD_SHORTCUTS = frozenset({"cmd+c", "cmd+x"})
_CLIPBOARD_VERBS = frozenset({"copy", "copy_page"})
_ELEMENT_VERBS = frozenset({"press", "open", "menu"})
_ACTIVATION_KEYS = frozenset({"enter", "space"})


def is_clipboard_label(label: str) -> bool:
    """Whether a label names an explicit Copy or Cut control or menu command."""
    return clipboard_shortcuts.matches_label(label, _CLIPBOARD_LABEL_KEY)


def is_clipboard_shortcut(shortcut: str) -> bool:
    """Whether a menu item shortcut is a copy or cut key combination."""
    return bool(shortcut) and clipboard_shortcuts.normalized_keys(shortcut) in _CLIPBOARD_SHORTCUTS


def is_context_menu(snapshot: Snapshot | None, element: Element | None) -> bool:
    """Whether the element or snapshot belongs to an open context menu."""
    if element is not None and element.region == "context":
        return True
    if snapshot is None:
        return False

    return bool(snapshot.context_menu) or snapshot.scope == CONTEXT_MENU


def context_menu_owner_handles(snapshot: Snapshot | None, element: Element | None) -> list[object | None]:
    """Owner handles a copy on an open context menu must validate; [None] fails closed."""
    if not is_context_menu(snapshot, element) and not is_context_menu_noted():
        return []

    owner = context_menu_owner()

    return [owner]


def is_keyboard_copy(action: Action) -> bool:
    """Whether the action is a shortcut that puts the focused text on the clipboard."""
    if action.verb != "key" or action.text is None:
        return False

    return clipboard_shortcuts.is_command_shortcut(action.text, _CLIPBOARD_KEYS)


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

    if clipboard_shortcuts.normalized_keys(action.text or "") not in _ACTIVATION_KEYS:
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
