from __future__ import annotations

import re

from . import strictness
from .snapshot import Element, Snapshot

BOX_KINDS = frozenset({"textfield", "combobox"})
CELL_ADDRESS = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
REACH_BY_ADDRESS = ('The field #{id} holds the address of the current cell of this spreadsheet. Reach any cell by its '
                    'address, never by a point: type #{id} "B5", then key enter, then type "the value" and key enter.')
REACH_BY_ID = ('The cells of this spreadsheet are in the list, named by their address. Press the cell by its id, never '
               'by a point, then type "the value" and key enter: a cell left open keeps nothing.')
FILL_DOWN = 'Fill cells one below another with one line: type "=B2*2\\n=B3*2\\n=B4*2", then key enter.'
LEAST_LISTED_CELLS = 4


def hint(snapshot: Snapshot | None) -> str:
    """How to reach and fill the cells of the sheet in front, or an empty text when there is none."""
    reach = _reach(snapshot)

    return f"{reach} {FILL_DOWN}" if reach else ""


def is_a_sheet(snapshot: Snapshot | None) -> bool:
    """Whether the window in front is a sheet whose cells are known by their address."""
    return bool(_reach(snapshot))


def _reach(snapshot: Snapshot | None) -> str:
    for element in snapshot.elements if snapshot is not None else ():
        if holds_an_address(element) and element.enabled and element.handle is not None:
            return REACH_BY_ADDRESS.format(id=element.id)

    return REACH_BY_ID if _lists_its_cells(snapshot) else ""


def _lists_its_cells(snapshot: Snapshot | None) -> bool:
    """Whether the read names the cells of a sheet by their address, as in "B5" or "B5 1450"."""
    named = [element for element in snapshot.elements if element.kind == "cell" and element.enabled
             and CELL_ADDRESS.fullmatch(element.label.partition(" ")[0])] if snapshot is not None else []

    return len(named) >= LEAST_LISTED_CELLS


def holds_an_address(element: Element) -> bool:
    """Whether a field shows the address of a cell. A sheet only follows it after a real click, not a focus set for it."""
    return (element.kind in BOX_KINDS and not element.secure
            and CELL_ADDRESS.fullmatch(element.value.strip()) is not None)


def is_cell_editor(element: Element, snapshot: Snapshot | None) -> bool:
    """Whether a text area with no name belongs to a sheet of a page, where it edits the current cell."""
    if element.kind != "textarea" or element.label or not element.in_web or snapshot is None or strictness.is_strict():
        return False

    return any(holds_an_address(other) for other in snapshot.elements)
