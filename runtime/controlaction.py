from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Protocol, TypeVar

from . import ax_labels, cellbox, controls, scope, strictness, widget

if TYPE_CHECKING:
    from .actions import Action
    from .livecontrol import Accessibility, FocusAccessibility
    from .snapshot import Element, Snapshot

TEXT_INPUT_KINDS = frozenset({"textfield", "textarea", "searchfield", "combobox", "datefield"})
MENU_KINDS = frozenset({"menu", "menuitem"})
PRESSED_KINDS = MENU_KINDS | {"button", "link", "checkbox", "radio", "menubutton", "switch", "disclosure", "tab"}
NOT_A_FIELD = ("the focused element is not an editable text field: name a field with #N, or, on a page that reads "
               "single keys, send one key line for each character")
KNOWN_CONTROL_KINDS = frozenset(controls.ACTIONABLE.values())
DISMISS_OR_MOVE_KEYS = frozenset({"escape", "esc", "tab", "left", "right", "up", "down"})
FOCUS_ANCESTOR_LIMIT = 16   # how far up from the focused element the read's own element is looked for
DIALOG_TAKES_NO_TEXT = "a {what}{name} is open and takes no text here: answer or dismiss it first"
NO_WINDOW_FOR_TEXT = "the app in front has no window to type in: open one first, then type"
DIALOG_NAME_WORDS = 6       # how much of a dialog's first words name it when its window has no title


def as_meant(action: Action, snapshot: Snapshot | None) -> Action:
    """The line with a `menu` on an item of a menu taken for a press of it: an item has no menu of its own to open.

    A text for a nameless area of a sheet goes to the current cell, which is what such an area writes in: giving it the
    keyboard would take it from the cell.
    """
    element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
    kind = element.kind if element is not None else action.kind
    if action.verb in ("type", "paste") and element is not None and cellbox.is_cell_editor(element, snapshot):
        return replace(action, target=None, raw="")

    return replace(action, verb="press", raw="") if action.verb == "menu" and kind in MENU_KINDS else action


def key_only_dismisses_or_moves(combo: str) -> bool:
    """Whether a key combo only dismisses or moves and never commits what is on screen. A modifier
    makes the key do more than move (cmd+down opens what is selected), so only a bare key counts."""
    keys = combo.lower().replace(" ", "").split("+")

    return len(keys) == 1 and keys[0] in DISMISS_OR_MOVE_KEYS


class ControlView(Protocol):
    id: int
    role: str
    kind: str
    enabled: bool
    in_web: bool
    focused: bool
    marked: bool
    secure: bool
    offscreen: bool
    label: str
    value: str
    value_range: str
    shortcut: str
    handle: object


View = TypeVar("View", bound=ControlView)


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
        return ("a slider or stepper takes a number within its range, or moves with the arrow keys: "
                "the target is not an editable text field")

    if attributes is not None and reports_read_only(attributes):
        return "the focused element is read-only" if is_focused else "element is read-only"

    if not is_text_input(element):
        if may_take_keys(element) or is_focused and element.kind not in KNOWN_CONTROL_KINDS:
            return None

        return NOT_A_FIELD if is_focused else "the target element is not an editable text field"

    return None


def may_take_keys(element: ControlView) -> bool:
    """Whether what is typed can mean something there: a cell, a list, a canvas, or a page that reads keys."""
    return not strictness.is_strict() and (element.in_web or element.kind not in PRESSED_KINDS)


def is_text_input(element: ControlView) -> bool:
    """Whether the element accepts typed text or a paste."""
    return element.role in controls.TEXT_ROLES or element.kind in TEXT_INPUT_KINDS


def is_editable_text(element: ControlView) -> bool:
    """Whether the element is a plain editable text field a bare type or paste may land in."""
    return element.handle is not None and element.enabled and not element.secure and is_text_input(element)


def dialog_refusal(kind: str, window: str, texts: Iterable[str]) -> str | None:
    """The failure for a bare type or paste when the dialog in front holds no field to take it.

    Args:
        kind: The dialog a read marked the window with ("sheet" or "dialog"), or "" for none.
        window: The title a read gives the window that carries the dialog.
        texts: The visible static text, to name a dialog the read gives no title for.
    """
    if not kind:
        return None
    name = _dialog_name(kind, window, texts)

    return DIALOG_TAKES_NO_TEXT.format(what=kind, name=name)


def _dialog_name(kind: str, window: str, texts: Iterable[str]) -> str:
    """A dialog's title for a failure, or the first words of its own text when it has none. A sheet
    is attached to a window: the title a read gives is its parent's, so its own text names it."""
    title = "" if kind == scope.SHEET else str(window or "").strip()
    if title:
        return f' "{title}"'
    first = next((str(text).strip() for text in texts if str(text).strip()), "")
    if not first:
        return ""
    return f' starting "{" ".join(first.split()[:DIALOG_NAME_WORDS])}"'


def holds_replaceable_value(element: ControlView) -> bool:
    """Whether a one-line field already holds a value that typed text takes the place of."""
    return bool(element.value) and element.role in ("AXTextField", "AXSearchField", "AXComboBox")


def text_target(element: View) -> View | None:
    """The element as an explicit type or paste target, or None when it cannot take text."""
    return element if element.handle is not None and is_text_input(element) else None


def editable_text_fields(elements: Iterable[View]) -> list[View]:
    """The window's editable text fields, in the order they were read."""
    return [element for element in elements if is_editable_text(element)]


def fields_for_text(elements: Sequence[View]) -> list[View]:
    """The fields a text with no place of its own may go to: those of the page when there is one, not the address."""
    has_page = any(element.in_web for element in elements)

    return [field for field in editable_text_fields(elements) if field.in_web or not has_page]


def keyboard_element(elements: Iterable[View], live_handle: object) -> View | None:
    """The element the keyboard is in: the app's own focused element when the read holds it,
    else the read's own focus flags, a text control first."""
    items = list(elements)
    matched = next((element for element in items if element.handle is not None and element.handle == live_handle), None)
    if matched is not None:
        return matched

    flagged = [element for element in items if element.focused]

    return next((element for element in flagged if is_text_input(element)), None) or next(iter(flagged), None)


def named_live_element(accessibility: Accessibility, handle: object | None,
                       elements: Iterable[ControlView]) -> Element | None:
    """The app's own focused element as a read element, when its role is one that is acted on."""
    if handle is None:
        return None
    from .axtree import Element, is_secure_subrole

    try:
        raw = accessibility.attrs(handle, ["AXRole", "AXTitle", "AXDescription", "AXSubrole", "AXEnabled"]) or {}
    except Exception:  # noqa: BLE001  an unreadable element cannot be named
        return None
    role, sub = str(raw.get("AXRole") or ""), str(raw.get("AXSubrole") or "")
    kind = controls.short_kind(role, sub)
    if kind is None:
        return None
    label = ax_labels.live_name(raw, ("AXTitle", "AXDescription"))
    secure = is_secure_subrole(sub)
    number = max((element.id for element in elements), default=0) + 1

    return Element(number, role, "securefield" if secure else kind, label, subrole=sub,
                   secure=secure, handle=handle, focused=True,
                   enabled=controls.reports_enabled(raw.get("AXEnabled")))


def mark_focused(elements: Iterable[View], accessibility: FocusAccessibility, pid: int) -> object | None:
    """Mark the one element the app says has the keyboard: its focused element, or the nearest
    ancestor of it the read holds. Per-node flags stand only when the app names no focused element,
    so a row that merely reports AXFocused never passes for the keyboard. Returns the app's focused
    element when the read does not hold it."""
    from .livecontrol import focused_element

    live_handle = focused_element(accessibility, pid)
    if live_handle is None:
        return None

    items = list(elements)
    by_handle = {element.handle: element for element in items if element.handle is not None}
    held = _nearest_held_ancestor(accessibility, live_handle, by_handle)
    for element in items:
        element.focused = element is by_handle.get(held)

    return None if live_handle in by_handle else live_handle


def is_focused_as_read(elements: Iterable[View], accessibility: FocusAccessibility, pid: int) -> bool:
    """Whether the keyboard is, right now, on the element a read marked, or on none when it marked none."""
    from .livecontrol import focused_element

    live_handle = focused_element(accessibility, pid)
    if live_handle is None:
        return False

    by_handle = {element.handle: element for element in elements if element.handle is not None}
    held = _nearest_held_ancestor(accessibility, live_handle, by_handle)

    return [element.handle for element in elements if element.focused] == ([held] if held is not None else [])


def _nearest_held_ancestor(accessibility: FocusAccessibility, handle: object,
                           by_handle: Mapping[object, object]) -> object | None:
    """Walk up from a handle to the nearest one the read holds, stopping at the walk limit."""
    for _ in range(FOCUS_ANCESTOR_LIMIT):
        if handle is None or handle in by_handle:
            return handle
        handle = _parent_handle(accessibility, handle)

    return None


def _parent_handle(accessibility: FocusAccessibility, handle: object) -> object | None:
    try:
        return accessibility.attr_raw(handle, "AXParent")
    except Exception:  # noqa: BLE001  a vanished element has no ancestor
        return None


def name_the_fields(fields: Iterable[ControlView]) -> str:
    """A failure detail that names the editable fields by id, so the planner can pick one."""
    choices = ", ".join(f"#{field.id} {field.kind}" for field in fields)

    return f"several editable fields could take the text: name one ({choices})"


def control_fingerprints(elements: Iterable[ControlView]) -> tuple[int, int]:
    """Hash numeric and menu states together without retaining their values in history."""
    numbers = []
    menus = []
    for element in elements:
        if element.offscreen or element.secure:
            continue

        if element.kind in widget.NUMERIC_KINDS:
            numbers.append((element.kind, element.label, element.value, element.value_range))
        if element.kind in MENU_KINDS:
            menus.append((element.kind, element.label, element.enabled, element.marked, element.shortcut))

    return hash(tuple(numbers)), hash(tuple(menus))
