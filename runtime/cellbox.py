from __future__ import annotations

import re

from .snapshot import Element, Snapshot

BOX_KINDS = frozenset({"textfield", "combobox"})
CELL_ADDRESS = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
REACH_BY_ADDRESS = ('The field #{id} holds the address of the current cell of this spreadsheet. Reach any cell by its '
                    'address, never by a point: type #{id} "B5", then key enter, then type "the value" and key enter.')


def hint(snapshot: Snapshot | None) -> str:
    """How to reach a cell when a field of the window holds the address of the current one, or an empty text."""
    for element in snapshot.elements if snapshot is not None else ():
        if holds_an_address(element) and element.enabled and element.handle is not None:
            return REACH_BY_ADDRESS.format(id=element.id)

    return ""


def holds_an_address(element: Element) -> bool:
    """Whether a field shows the address of a cell. A sheet only follows it after a real click, not a focus set for it."""
    return (element.kind in BOX_KINDS and not element.secure
            and CELL_ADDRESS.fullmatch(element.value.strip()) is not None)
