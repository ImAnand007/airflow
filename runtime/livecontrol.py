from __future__ import annotations

from typing import Protocol

from vendor.opendive.mac import tree as T

from . import livename, surface
from .ax_labels import LABEL_CHARACTER_LIMIT
from .axtree import Element, TEXT_ROLES, plain
from .rows import ROW_KINDS

LIVE_ATTRIBUTE_NAMES = ["AXRole", "AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp",
                        "AXEnabled", "AXFocused", "AXSubrole", "AXReadOnly", "AXEditable",
                        "AXMenuItemMarkChar"]
OFFSCREEN_WEB_ATTRIBUTE_NAMES = ["AXRole", "AXEnabled", "AXReadOnly", "AXEditable", "AXFocused"]
CHILD_ATTRIBUTE_NAMES = ["AXRole", "AXValue", "AXTitle", "AXDescription"]
TEXT_CONTAINER_ROLES = ("AXStaticText", "AXTextField")
ELEMENT_NAME_ATTRIBUTES = ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")
CHILD_TEXT_DEPTH_LIMIT = 2
CHILD_TEXT_PART_LIMIT = 4
CHILD_NAME_CHARS = 60
ELEMENT_NAME_CHARS = 80


class Accessibility(Protocol):
    def attr(self, handle: object, name: str) -> object: ...

    def attrs(self, handle: object, names: list[str]) -> object: ...


class FocusAccessibility(Protocol):
    def app_element(self, pid: int) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...


def focused_element(accessibility: FocusAccessibility, pid: int) -> object | None:
    """The app's own focused element, or None when it cannot be read."""
    try:
        return accessibility.attr_raw(accessibility.app_element(pid), "AXFocusedUIElement")
    except Exception:  # noqa: BLE001  an unreadable focus is not presumed
        return None


def live_attrs(accessibility: Accessibility, handle: object,
               names: list[str] | None = None) -> dict[str, object]:
    """Read live attributes of an element; an unreadable one counts as changed."""
    try:
        raw = accessibility.attrs(handle, names or LIVE_ATTRIBUTE_NAMES)
    except Exception:  # noqa: BLE001  an unreadable element is treated as changed
        return {}

    return raw if isinstance(raw, dict) else {}


def control_attributes(accessibility: Accessibility, element: Element) -> dict[str, object]:
    """Read the live attributes that say whether a control is still usable."""
    if element.in_web and element.offscreen:
        return live_attrs(accessibility, element.handle, OFFSCREEN_WEB_ATTRIBUTE_NAMES)

    return live_attrs(accessibility, element.handle)


def live_child_text(accessibility: Accessibility, handle: object, depth: int = 0) -> str | None:
    """Read the child-derived label live, for rows and buttons named by their content."""
    if depth > CHILD_TEXT_DEPTH_LIMIT:
        return None

    try:
        raw = accessibility.attrs(handle, ["AXChildren"])
    except Exception:  # noqa: BLE001
        return None

    children = raw.get("AXChildren") if isinstance(raw, dict) else None
    if not isinstance(children, (list, tuple)) or not children:
        return None

    parts: list[str] = []
    for child in children:
        for piece in _child_text_pieces(accessibility, child, depth):
            if piece and piece not in parts:
                parts.append(piece)

        if len(parts) >= CHILD_TEXT_PART_LIMIT:
            break

    return " | ".join(parts) if parts else None


def _child_text_pieces(accessibility: Accessibility, child: object, depth: int) -> list[str]:
    if isinstance(child, dict):
        piece = _attribute_text(child)
        return [piece[:CHILD_NAME_CHARS]] if piece else []

    try:
        current = accessibility.attrs(child, CHILD_ATTRIBUTE_NAMES)
    except Exception:  # noqa: BLE001
        return []

    if not isinstance(current, dict):
        return []

    piece = _attribute_text(current)
    if piece:
        return [piece[:CHILD_NAME_CHARS]]

    nested = live_child_text(accessibility, child, depth + 1)
    return [part for part in (nested or "").split(" | ") if part]


def _attribute_text(attributes: dict[str, object]) -> str:
    value = attributes.get("AXValue")
    has_value = attributes.get("AXRole") in TEXT_CONTAINER_ROLES and isinstance(value, str)
    text = plain(value) if has_value else ""

    return text or plain(attributes.get("AXTitle")) or plain(attributes.get("AXDescription"))


def still_same(accessibility: Accessibility, element: Element,
               raw: dict[str, object] | None = None) -> bool:
    """Whether the live element still has the role and label the snapshot saw."""
    if element.handle is None:
        return False

    if element.in_web and element.offscreen:
        # Out of view in a page: its name is not asked for (runtime/axtree.py: NAMING, a
        # browser can crash on it). That it is still there, with the same role, is enough.
        role = raw.get("AXRole") if raw is not None else accessibility.attr(element.handle, "AXRole")
        return role == element.role

    if raw is None:
        raw = control_attributes(accessibility, element)

    if not raw or raw.get("AXRole") != element.role:
        return False

    if element.kind == surface.SURFACE_KIND:
        return True

    if element.kind in ("menu", "menuitem"):
        return _same_menu_item(element, raw)

    if element.child_derived and element.role in TEXT_CONTAINER_ROLES:
        return _same_own_text(accessibility, element)

    if element.child_derived:
        return _same_child_derived(accessibility, element)

    return _same_element_name(element, raw)


def _same_menu_item(element: Element, raw: dict[str, object]) -> bool:
    if plain(raw.get("AXTitle")) != element.label.rsplit(" > ", 1)[-1]:
        return False

    return element.marked == bool(str(raw.get("AXMenuItemMarkChar") or "").strip())


def _same_own_text(accessibility: Accessibility, element: Element) -> bool:
    """Whether an item named by the text it holds still holds it, as far as its label was kept."""
    live = plain(live_attrs(accessibility, element.handle, ["AXValue"]).get("AXValue"))

    return bool(live) and live[:LABEL_CHARACTER_LIMIT] == element.label


def _same_child_derived(accessibility: Accessibility, element: Element) -> bool:
    # The label was put together from the texts inside (a row of files: name, date, size).
    # Read again it need not come out letter for letter the same (a clock that moved on, a
    # piece more or less), so what is asked is that the thing is still the same one: its
    # first text, which is its name, is still in there.
    child = live_child_text(accessibility, element.handle)
    if child is None:
        return False

    first = T.clean(element.label.split(" | ", 1)[0])[:CHILD_NAME_CHARS]

    pieces = [T.clean(piece) for piece in child.split(" | ")]
    has_live_figure = element.kind not in ROW_KINDS and any(livename.is_same_name(first, piece) for piece in pieces)

    return bool(first) and (first in pieces or has_live_figure)


def _same_element_name(element: Element, raw: dict[str, object]) -> bool:
    now = [plain(raw.get(key))[:ELEMENT_NAME_CHARS] for key in ELEMENT_NAME_ATTRIBUTES]
    now = [name for name in now if name]
    if element.label:
        return any(livename.is_same_name(element.label, name) for name in now)

    return True if element.role in TEXT_ROLES else not raw or raw.get("AXRole") == element.role
