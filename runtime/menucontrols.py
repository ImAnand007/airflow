from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Mapping, Sequence
from typing import Protocol

from vendor.opendive.mac.tree import frame_of

from .ax_labels import plain
from .controls import is_on, reports_enabled, short_kind
from .snapshot import Element

MENU_ROLE = "AXMenu"
ITEM_ROLE = "AXMenuItem"
CONTROL_ROLES = frozenset({"AXButton", "AXCheckBox", "AXRadioButton", "AXCell"})
HOLDER_ROLES = frozenset({"AXGroup", MENU_ROLE})
LISTED_APART_ROLES = frozenset({ITEM_ROLE, "AXStaticText"})
READ_ATTRIBUTES = ("AXRole", "AXTitle", "AXDescription", "AXEnabled", "AXValue", "AXFrame", "AXPosition", "AXSize",
                   "AXChildren")
ITEM_ATTRIBUTES = ("AXRole", "AXTitle", "AXEnabled", "AXMenuItemMarkChar")
MOST_ITEMS = 60         # of the menu, and of all its submenus together
MOST_SUBMENU_ITEMS = 12     # of one submenu ("Open With" can list every app)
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


def items(accessibility: MenuAccessibility, menus: list[object]) -> list[tuple]:
    """(path, handle, enabled, marked) per item of the open menus, with one level of the submenus inside them."""
    found: list[tuple] = []
    for menu in menus:
        _read_items(accessibility, menu, (), found)

    return found


def _read_items(accessibility: MenuAccessibility, menu: object, path: tuple[str, ...], found: list[tuple]) -> None:
    room = min(MOST_ITEMS - len(found), MOST_SUBMENU_ITEMS if path else MOST_ITEMS)
    last = len(found) + room

    for handle, attributes in held(accessibility, menu):
        if len(found) >= last:
            return

        title = plain(attributes.get("AXTitle"))
        if attributes.get("AXRole") != ITEM_ROLE or not title or _is_variant(accessibility, handle):
            continue

        submenu = None if path else next(iter(open_menus(accessibility, handle)), None)
        if submenu is not None:
            _read_items(accessibility, submenu, (title,), found)
            continue

        is_marked = bool(str(attributes.get("AXMenuItemMarkChar") or "").strip())
        found.append((path + (title,), handle, reports_enabled(attributes.get("AXEnabled")), is_marked))


def held(accessibility: MenuAccessibility, menu: object) -> Iterator[tuple[object, Mapping[str, object]]]:
    """What a menu holds, in its order: a page can put items in groups, or a submenu among the items it is of."""
    waiting = deque(accessibility.attr_raw(menu, "AXChildren") or ())
    for _ in range(MOST_READS):
        if not waiting:
            return

        handle = waiting.popleft()
        attributes = accessibility.attrs(handle, ITEM_ATTRIBUTES) or {}
        if attributes.get("AXRole") in HOLDER_ROLES:
            waiting.extendleft(reversed(list(accessibility.attr_raw(handle, "AXChildren") or ())))
        else:
            yield handle, attributes


def _is_variant(accessibility: MenuAccessibility, item: object) -> bool:
    """Whether an item is the one that a held key shows in the place of another."""
    primary = accessibility.attr_raw(item, "AXMenuItemPrimaryUIElement")
    return primary is not None and primary != item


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
