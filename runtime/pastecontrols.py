from __future__ import annotations

from .actions import Action
from .clipboard_shortcuts import is_command_shortcut, matches_label, normalized_keys as normalized_keys
from .controlaction import is_text_input
from .scope import CONTEXT_MENU
from .snapshot import Element, Snapshot

_PASTE_KEY = "cmd+v"
_PASTE_KEYS = frozenset({"v"})
_PASTE_LABEL_KEY = "paste_labels"
_ACTIVATION_KEYS = frozenset({"enter", "space"})
_PASTE_ELEMENT_VERBS = frozenset({"press", "open", "menu"})
_PASTE_KINDS = frozenset({"menu", "menuitem", "button", "link", "menubutton", "popup",
                          "checkbox", "radio", "tab"})
_PASTE_ROLES = frozenset({"AXMenuItem", "AXButton", "AXLink", "AXMenuButton", "AXPopUpButton",
                          "AXCheckBox", "AXRadioButton", "AXTab"})
_MENU_KINDS = frozenset({"menu", "menuitem"})


def is_paste_key(combo: str) -> bool:
    """Whether a key combo is the paste shortcut, including modifier aliases."""
    return normalized_keys(combo) == _PASTE_KEY or is_command_shortcut(combo, _PASTE_KEYS)


def is_paste_label(label: str) -> bool:
    """Whether a label names an explicit Paste control or menu command."""
    return matches_label(label, _PASTE_LABEL_KEY)


def is_paste_shortcut(shortcut: str) -> bool:
    """Whether a menu item shortcut is the paste key combination."""
    return bool(shortcut) and normalized_keys(shortcut) == _PASTE_KEY


def _is_control(element: Element) -> bool:
    return element.role in _PASTE_ROLES or element.kind in _PASTE_KINDS


def _is_menu(element: Element) -> bool:
    return element.role == "AXMenuItem" or element.kind in _MENU_KINDS


def is_paste_element(element: Element | None) -> bool:
    """Whether a control or menu item explicitly pastes the clipboard."""
    if element is None or not _is_control(element):
        return False
    if is_paste_label(element.label):
        return True

    return _is_menu(element) and is_paste_shortcut(element.shortcut)


def is_paste_activation_key(combo: str) -> bool:
    """Whether a key activates the focused control."""
    return normalized_keys(combo) in _ACTIVATION_KEYS


def focused_paste_element(snapshot: Snapshot | None) -> Element | None:
    """The focused Paste control or menu item in a snapshot, if one is focused."""
    if snapshot is None:
        return None

    return next((element for element in snapshot.elements
                 if element.focused and is_paste_element(element)), None)


def is_paste_action(action: Action, element: Element | None = None,
                    snapshot: Snapshot | None = None) -> bool:
    """Whether an action pastes by verb, shortcut, control or focused activation."""
    if action.verb == "paste":
        return True
    if action.verb == "key":
        if is_paste_key(action.text or ""):
            return True
        if not is_paste_activation_key(action.text or ""):
            return False
        if is_paste_element(element):
            return True

        return focused_paste_element(snapshot) is not None
    if action.verb in _PASTE_ELEMENT_VERBS:
        return is_paste_element(element)

    return False


def is_context_paste(action: Action, element: Element | None = None,
                     snapshot: Snapshot | None = None) -> bool:
    """Whether a paste action targets or runs under an open context menu."""
    if not _is_context_menu(snapshot, element):
        return False

    return is_paste_action(action, element, snapshot)


def _is_context_menu(snapshot: Snapshot | None, element: Element | None) -> bool:
    if element is not None and element.region == "context":
        return True
    if snapshot is None:
        return False

    return bool(snapshot.context_menu) or snapshot.scope == CONTEXT_MENU


def has_verified_editable_focus(snapshot: Snapshot | None) -> bool:
    """Whether the snapshot shows one unambiguous focused editable control."""
    if snapshot is None:
        return False

    focused = [element for element in snapshot.elements if element.focused]
    if len(focused) != 1:
        return False

    element = focused[0]
    if not element.enabled or element.offscreen or element.seen:
        return False

    return is_text_input(element)
