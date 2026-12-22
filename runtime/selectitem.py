from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from .controls import reports_selected
from .rows import ROW_KINDS
from .snapshot import Element

PICTURE_ROLES = ("AXImage", "AXIcon")
MOST_PARENTS = 4                             # between a picture and the list that holds it
LONGEST_WAIT_SECONDS = 0.3
POLL_SECONDS = 0.02


class Accessibility(Protocol):
    def attr(self, element: object, name: str) -> object: ...

    def attr_raw(self, element: object, name: str) -> object: ...

    def set_attr(self, element: object, name: str, value: object) -> int: ...


def is_list_item(element: Element, accessibility: Accessibility) -> bool:
    """Whether a list of the app holds this element as one of its items: a row, a cell, a file shown as an icon."""
    if element.in_web:
        return False
    if element.role not in PICTURE_ROLES:
        return element.kind in ROW_KINDS

    return not element.seen and bool(_lists(_holders(element.handle, accessibility), accessibility))


def select_picture(element: Element, accessibility: Accessibility, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Make a picture the selection of the list that holds it, and say whether the list took it.

    A file shown as an icon accepts a press and does nothing with it: only its list can select it.
    """
    if element.role not in PICTURE_ROLES or element.in_web:
        return False

    holders = _holders(element.handle, accessibility)
    items = [element.handle, *holders[:1]]               # a list holds the picture itself, or the box around it
    lists = _lists(holders, accessibility)
    if not lists:
        return False

    return any(accessibility.set_attr(lists[0], "AXSelectedChildren", [item]) == 0
               and _is_selected(element, accessibility, sleep) for item in reversed(items) if item is not lists[0])


def _holders(handle: object, accessibility: Accessibility) -> list[object]:
    holders: list[object] = []
    while len(holders) < MOST_PARENTS:
        handle = accessibility.attr_raw(handle, "AXParent")
        if handle is None:
            break
        holders.append(handle)

    return holders


def _lists(holders: list[object], accessibility: Accessibility) -> list[object]:
    return [holder for holder in holders if accessibility.attr_raw(holder, "AXSelectedChildren") is not None]


def _is_selected(element: Element, accessibility: Accessibility, sleep: Callable[[float], None]) -> bool:
    for _ in range(round(LONGEST_WAIT_SECONDS / POLL_SECONDS)):
        if reports_selected(accessibility.attr(element.handle, "AXSelected")):
            return True
        sleep(POLL_SECONDS)

    return False
