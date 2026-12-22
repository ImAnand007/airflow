from __future__ import annotations

from typing import Protocol

MENU_ROLE = "AXMenu"


class MenuAccessibility(Protocol):
    def attr(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host decodes it."""
        ...

    def attr_raw(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host returns it."""
        ...


def open_menus(accessibility: MenuAccessibility, owner: object) -> list[object]:
    """Every menu open where `owner` shows one: a page draws a submenu beside the menu it is of, not inside it."""
    is_a_menu = accessibility.attr(owner, "AXRole") == MENU_ROLE
    holder = accessibility.attr_raw(owner, "AXParent") if is_a_menu else owner
    children = accessibility.attr_raw(holder, "AXChildren") if holder is not None else None
    found = [child for child in children or () if accessibility.attr(child, "AXRole") == MENU_ROLE]

    return [owner] if is_a_menu and owner not in found else found
