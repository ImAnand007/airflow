from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from typing import Protocol

from vendor.opendive.mac.tree import frame_of

from .ax_labels import plain
from .controls import is_on, reports_enabled, short_kind
from .snapshot import Element

MENU_ROLE = "AXMenu"
CONTROL_ROLES = frozenset({"AXButton", "AXCheckBox", "AXRadioButton", "AXCell"})
LISTED_APART_ROLES = frozenset({MENU_ROLE, "AXMenuItem", "AXStaticText"})
READ_ATTRIBUTES = ("AXRole", "AXTitle", "AXDescription", "AXEnabled", "AXValue", "AXFrame", "AXPosition", "AXSize",
                   "AXChildren")
MOST_CONTROLS = 120     # a palette of colours has about a hundred
MOST_READS = 300        # its rows and the groups around them included


class MenuAccessibility(Protocol):
    def attr(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host decodes it."""
        ...

    def attr_raw(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host returns it."""
        ...

    def attrs(self, handle: object, names: Sequence[str]) -> Mapping[str, object]:
        """Several attributes of an element in one read."""
        ...


def open_menus(accessibility: MenuAccessibility, owner: object) -> list[object]:
    """Every menu open where `owner` shows one: a page draws a submenu beside the menu it is of, not inside it."""
    is_a_menu = accessibility.attr(owner, "AXRole") == MENU_ROLE
    holder = accessibility.attr_raw(owner, "AXParent") if is_a_menu else owner
    children = accessibility.attr_raw(holder, "AXChildren") if holder is not None else None
    found = [child for child in children or () if accessibility.attr(child, "AXRole") == MENU_ROLE]

    return [owner] if is_a_menu and owner not in found else found


def listed(accessibility: MenuAccessibility, owner: object, first_id: int) -> list[Element]:
    """The named controls the open menus of a page hold besides their items, such as the colours of a palette."""
    controls: list[Element] = []
    waiting = deque(child for menu in open_menus(accessibility, owner)
                    for child in accessibility.attr_raw(menu, "AXChildren") or ())
    reads = 0

    while waiting and reads < MOST_READS and len(controls) < MOST_CONTROLS:
        handle, reads = waiting.popleft(), reads + 1
        attributes = accessibility.attrs(handle, READ_ATTRIBUTES) or {}
        if attributes.get("AXRole") in LISTED_APART_ROLES:
            continue

        control = _control(handle, attributes, first_id + len(controls))
        if control is None:
            waiting.extend(attributes.get("AXChildren") or ())
        else:
            controls.append(control)

    return controls


def _control(handle: object, attributes: Mapping[str, object], identifier: int) -> Element | None:
    """The element a node of a menu is, or None for one that has no name or is not pressed."""
    role = str(attributes.get("AXRole") or "")
    label = plain(attributes.get("AXTitle")) or plain(attributes.get("AXDescription"))
    if role not in CONTROL_ROLES or not label:
        return None

    return Element(identifier, role, short_kind(role) or "", label, enabled=reports_enabled(attributes.get("AXEnabled")),
                   selected=is_on(role, attributes.get("AXValue")), frame=frame_of(dict(attributes)), handle=handle,
                   in_web=True, region="context")
