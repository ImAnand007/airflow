from __future__ import annotations

import re

from .snapshot import Snapshot

BOX_KINDS = frozenset({"textfield", "combobox"})
CELL_ADDRESS = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
REACH_BY_ADDRESS = ('The field #{id} holds the address of the current cell of this spreadsheet. Reach any cell by its '
                    'address, never by a point: type #{id} "B5", then key enter, then type "the value" and key enter.')


def hint(snapshot: Snapshot | None) -> str:
    """How to reach a cell when a field of the window holds the address of the current one, or an empty text."""
    for element in snapshot.elements if snapshot is not None else ():
        is_box = element.kind in BOX_KINDS and element.enabled and not element.secure and element.handle is not None
        if is_box and CELL_ADDRESS.fullmatch(element.value.strip()):
            return REACH_BY_ADDRESS.format(id=element.id)

    return ""
