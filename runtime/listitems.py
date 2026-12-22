from __future__ import annotations

from collections.abc import Iterator

from . import ax_labels
from .controls import kind_for, reports_focused

NAME = "item_name"                           # marks a node of the tree as an item of a list
KIND = "icon"
CHOOSES = "chooses"                          # the node says which of its children is chosen
BROWSER_ROLE = "AXBrowser"
LIST_ROLE = "AXList"
TEXT_ROLES = ("AXStaticText", "AXTextField")
BOX_ROLES = ("AXGroup", "AXUnknown")


def mark_items(holder: dict, secure: frozenset[str]) -> None:
    """Name the items of a list that lets one of them be chosen and gives them no role of their own.

    A column of a browser holds plain texts, and a collection holds boxes around a picture and a text.

    Args:
        holder: A node of the tree, read with everything inside it.
        secure: The roles whose content is never read.
    """
    if holder.get("in_web"):
        return

    if holder.get("role") == BROWSER_ROLE:
        _mark_texts(holder, secure)
    elif _is_choosing_list(holder):
        _mark_boxes(holder, secure)


def _mark_texts(browser: dict, secure: frozenset[str]) -> None:
    """Only a column holds its items as texts: in any other list a field is a field, and a text is a text."""
    for column, *_ in ax_labels.with_regions(browser, secure):
        if not _is_choosing_list(column):
            continue
        for item in _items(column):
            if item.get("role") in TEXT_ROLES and not ax_labels.is_protected(item, secure):
                item[NAME] = _text_name(item)


def _mark_boxes(holder: dict, secure: frozenset[str]) -> None:
    for item in _items(holder):
        if item.get("role") in BOX_ROLES and not ax_labels.is_protected(item, secure):
            item[NAME] = _box_name(item, secure)


def _is_choosing_list(node: dict) -> bool:
    return node.get("role") == LIST_ROLE and bool(node.get(CHOOSES))


def _items(holder: dict) -> Iterator[dict]:
    for child in holder.get("children") or ():
        if child.get("role") == LIST_ROLE:
            yield from _items(child)         # a section of the list
        else:
            yield child


def _text_name(item: dict) -> str:
    """What the text says, or nothing for a field with a label or one that is being renamed."""
    if ax_labels.label(item) or reports_focused(item.get("focused")):
        return ""

    return ax_labels.plain(item.get("value"))[:ax_labels.LABEL_CHARACTER_LIMIT]


def _box_name(item: dict, secure: frozenset[str]) -> str:
    """What the box shows, or nothing when it holds controls, which are listed on their own."""
    if any(_is_listed(node, secure) for node, *_ in ax_labels.with_regions(item, secure)):
        return ""

    return ax_labels.label(item) or ax_labels.descendant_text(item, secure)


def _is_listed(node: dict, secure: frozenset[str]) -> bool:
    kind = kind_for(node.get("role", ""), node.get("subrole", ""), in_web=False)
    if kind != KIND:
        return kind is not None

    return bool(ax_labels.label(node) or ax_labels.descendant_text(node, secure))
