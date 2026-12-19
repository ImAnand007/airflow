from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Protocol

from . import controls, widget

TEXT_INPUT_KINDS = frozenset({"textfield", "textarea", "searchfield", "combobox", "datefield"})
MENU_KINDS = frozenset({"menu", "menuitem"})
KNOWN_CONTROL_KINDS = frozenset(controls.ACTIONABLE.values())


class ControlView(Protocol):
    role: str
    kind: str
    enabled: bool
    marked: bool
    secure: bool
    offscreen: bool
    label: str
    value: str
    value_range: str
    shortcut: str
    handle: object


def reports_read_only(attributes: Mapping[str, object]) -> bool:
    """Whether live accessibility attributes say the control refuses edits."""
    if controls.reports_read_only(attributes.get("AXReadOnly")):
        return True

    editable = attributes.get("AXEditable")
    return editable is not None and not controls.reports_enabled(editable)


def typing_refusal(element: ControlView, attributes: Mapping[str, object] | None = None,
                   is_focused: bool = False) -> str | None:
    """Why typed text or a paste must not go to this control, or None when it may.

    Args:
        element: The snapshot element the input would reach.
        attributes: Live accessibility attributes read just before acting, when available.
        is_focused: Whether the text would go to the focused control with no #N target.
    """
    is_enabled = bool(element.enabled)
    if attributes is not None:
        is_enabled = is_enabled and controls.reports_enabled(attributes.get("AXEnabled"))

    if not is_enabled:
        return "the focused element is disabled" if is_focused else "element is disabled"

    if widget.is_pick_only(element.kind) or element.role in controls.CHOICE_ROLES:
        return "a select-only control does not take typed text: press it and choose an option"

    if widget.is_numeric(element.kind) or element.role in controls.NUMBER_ROLES:
        return "a slider or stepper moves with the arrow keys: the target is not an editable text field"

    if attributes is not None and reports_read_only(attributes):
        return "the focused element is read-only" if is_focused else "element is read-only"

    if not is_text_input(element):
        if is_focused and element.kind not in KNOWN_CONTROL_KINDS:
            return None

        prefix = "the focused" if is_focused else "the target"
        return f"{prefix} element is not an editable text field"

    return None


def is_text_input(element: ControlView) -> bool:
    """Whether the element accepts typed text or a paste."""
    return element.role in controls.TEXT_ROLES or element.kind in TEXT_INPUT_KINDS


def numeric_fingerprint(elements: Iterable[ControlView]) -> int:
    """Fingerprint the visible numeric controls without keeping their values."""
    states = (
        (element.kind, element.label, element.value, element.value_range)
        for element in elements
        if widget.is_numeric(element.kind) and not element.secure and not element.offscreen
    )
    return hash(tuple(states))


def menu_fingerprint(elements: Iterable[ControlView]) -> int:
    """Fingerprint the visible menu state without keeping labels or choices in history."""
    states = (
        (element.kind, element.label, element.enabled, element.marked, element.shortcut)
        for element in elements
        if element.kind in MENU_KINDS and not element.offscreen and not element.secure
    )
    return hash(tuple(states))
