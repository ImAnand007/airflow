from __future__ import annotations

import time
from collections.abc import Callable
from functools import partial
from typing import Protocol

from .controls import reports_selected
from .listitems import BOX_ROLES, KIND, LIST_ROLE, TEXT_ROLES
from .rows import ROW_KINDS
from .snapshot import Element

ITEM_ROLES = ("AXImage", "AXIcon", *TEXT_ROLES, *BOX_ROLES)
MOST_PARENTS = 4                             # between an item and the list that holds it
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
    if element.kind in ROW_KINDS:
        return True

    return _is_icon(element) and bool(_lists(_holders(element.handle, accessibility), accessibility))


def select_icon(element: Element, accessibility: Accessibility, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Make an icon the selection of the list that holds it, and say whether the list took it.

    A file shown as an icon accepts a press and does nothing with it: only its list can select it.
    """
    if element.in_web or not _is_icon(element):
        return False

    holders = _holders(element.handle, accessibility)
    lists = _lists(holders, accessibility)
    if not lists:
        return False

    boxes = [holder for holder in holders[:1] if accessibility.attr(holder, "AXRole") != LIST_ROLE]
    items = [*boxes, element.handle]                     # a list holds the icon itself, or the box around it

    for item in items:
        is_taken = item is not lists[0] and accessibility.set_attr(lists[0], "AXSelectedChildren", [item]) == 0
        if is_taken and _becomes_selected(partial(_is_selected, element, item, lists[0], accessibility), sleep):
            return True

    return False


def _is_icon(element: Element) -> bool:
    return element.kind == KIND and element.role in ITEM_ROLES and not element.seen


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


def _is_selected(element: Element, item: object, holder: object, accessibility: Accessibility) -> bool:
    """Whether the icon says it is selected, or its list says so when the icon never says it."""
    reported = accessibility.attr(element.handle, "AXSelected")
    if reported is None:
        return item in (accessibility.attr_raw(holder, "AXSelectedChildren") or ())

    return reports_selected(reported)


def _becomes_selected(is_selected: Callable[[], bool], sleep: Callable[[float], None]) -> bool:
    for _ in range(round(LONGEST_WAIT_SECONDS / POLL_SECONDS)):
        if is_selected():
            return True
        sleep(POLL_SECONDS)

    return False
