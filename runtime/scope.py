from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .snapshot import Element, Snapshot

SHEET = "sheet"
CONTEXT_MENU = "context menu"

# A sheet is modal to its window: while one is attached, nothing else in the window takes input.
# A popover, a drawer and a page's own dialog leave the window under them usable, so they are
# not surfaces on top: the whole window is read for them.
WINDOW_MODAL_ROLES = frozenset({"AXSheet"})


def surface_on_top(roles: list[str | None]) -> int | None:
    """Which of a window's children is the one surface on top of it.

    Args:
        roles: The role of each child of the window, None for a child that could not be read.

    Returns:
        The index of the window's only sheet; None when it has none, when it has more than one,
        or when a child could not be read (not certain: the whole window is read).
    """
    if any(role is None for role in roles):
        return None

    found = [index for index, role in enumerate(roles) if role in WINDOW_MODAL_ROLES]
    if len(found) != 1:
        return None

    return found[0]


def top_of_window(attributes: Sequence[Mapping[str, object] | None], probed: dict[int, Mapping[str, object]],
                  children: list) -> tuple[list, str]:
    """The children of a window to walk: its sheet alone when one is attached, else all of them.

    What was read of each child to know it is kept in `probed` for the walk to take instead of
    asking again, so knowing what is on top costs no extra call.

    Args:
        attributes: What was read of the first children of the window, None for one that could not be read.
        probed: The reads the walk takes, by the identity of the element.
        children: Every child of the window.

    Returns:
        The children to walk, and SHEET when they are the sheet alone.
    """
    on_top = surface_on_top([None if read is None else read.get("AXRole") for read in attributes])
    if on_top is not None:
        probed[id(children[on_top])] = attributes[on_top]
        return [children[on_top]], SHEET

    for child, read in zip(children, attributes):
        if read is not None:
            probed[id(child)] = read
    return children, ""


def is_context_menu(snapshot: Snapshot | None, element: Element | None) -> bool:
    """Whether the element or snapshot belongs to an open context menu."""
    if element is not None and element.region == "context":
        return True
    if snapshot is None:
        return False

    return bool(snapshot.context_menu) or snapshot.scope == CONTEXT_MENU
