from __future__ import annotations

import re

from . import strictness
from .snapshot import Element, Snapshot

BOX_KINDS = frozenset({"textfield", "combobox"})
GRID_KINDS = frozenset({"cell", "table", "grid"})
CELL_ADDRESS = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
RANGE_ADDRESS = re.compile(rf"{CELL_ADDRESS.pattern}:{CELL_ADDRESS.pattern}|[A-Z]{{1,3}}:[A-Z]{{1,3}}")
ROWS_ADDRESS = re.compile(r"[1-9][0-9]{0,6}:[1-9][0-9]{0,6}")
REACH_BY_ADDRESS = ('The field #{id} holds the address of the current cell of this spreadsheet. Reach any cell by its '
                    'address, never by a point: type #{id} "B5", then key enter, then type "the value" and key enter. '
                    '{next}')
SELECT_FIRST = ('The same field selects a row ("3:3"), a column ("B:B") or a range ("A1:B4"): to insert, delete, '
                "sort or format, select it there first, then press the page's own menus and buttons by their id. "
                'Typing replaces what a cell holds: type in an inserted row only once it is seen empty.')
GO_ON = ('The item chosen last from a menu was carried out: do not insert, sort or format the same again unless the '
         'request asks for more. Go on with what is left, and type in an inserted row only where the picture shows it '
         'empty.')
REACH_BY_ID = ('The cells of this spreadsheet are in the list, named by their address. Press the cell by its id, never '
               'by a point, then type "the value" and key enter: a cell left open keeps nothing.')
FILL_DOWN = 'Fill cells one below another with one line: type "=B2*2\\n=B3*2\\n=B4*2", then key enter.'
MARKS = ('This sheet takes the marks of the system: type "=B2*1{mark}5", never "=B2*1{other}5", also where the command '
         'says 1{other}5, and "=SUM(B2{separator}C2)". If the cells show an error, use the other marks: "=B2*1{other}5" '
         'and "=SUM(B2{other_separator}C2)".')
LEAST_LISTED_CELLS = 4


def hint(snapshot: Snapshot | None, decimal_mark: str, *, has_just_chosen: bool = False) -> str:
    """How to reach and fill the cells of the sheet in front, or an empty text when there is none.

    Told again how to insert right after it inserted a row, a planner inserts another one.

    Args:
        snapshot: The read of the window in front.
        decimal_mark: The mark of the system, which a sheet uses unless its own settings say otherwise.
        has_just_chosen: Whether the last thing done was to choose an item of a menu.
    """
    reach = _reach(snapshot)
    going_on = GO_ON if has_just_chosen else SELECT_FIRST

    return f"{reach.format(next=going_on)} {_marks(decimal_mark)} {FILL_DOWN}" if reach else ""


def is_a_sheet(snapshot: Snapshot | None) -> bool:
    """Whether the window in front is a sheet whose cells are known by their address."""
    return bool(_reach(snapshot))


def _marks(decimal_mark: str) -> str:
    """How numbers and arguments are written: a sheet whose decimal mark is a comma separates arguments by semicolons."""
    other, separator, other_separator = (",", ",", ";") if decimal_mark == "." else (".", ";", ",")

    return MARKS.format(mark=decimal_mark, other=other, separator=separator, other_separator=other_separator)


def _reach(snapshot: Snapshot | None) -> str:
    for element in snapshot.elements if snapshot is not None else ():
        if holds_an_address(element) and element.enabled and element.handle is not None:
            return REACH_BY_ADDRESS.format(id=element.id, next="{next}")

    return REACH_BY_ID if _lists_its_cells(snapshot) else ""


def _lists_its_cells(snapshot: Snapshot | None) -> bool:
    """Whether the read names the cells of a sheet by their address, as in "B5" or "B5 1450"."""
    named = [element for element in snapshot.elements if element.kind == "cell" and element.enabled
             and CELL_ADDRESS.fullmatch(element.label.partition(" ")[0])] if snapshot is not None else []

    return len(named) >= LEAST_LISTED_CELLS


def holds_an_address(element: Element) -> bool:
    """Whether a field shows the address of a cell or of what is selected.

    A sheet only follows it after a real click, not a focus set for it. Rows are written as an hour is, so they count
    only in a field with no name.
    """
    if element.kind not in BOX_KINDS or element.secure:
        return False

    address = element.value.strip()
    is_rows = not element.label and ROWS_ADDRESS.fullmatch(address) is not None

    return is_rows or any(form.fullmatch(address) for form in (CELL_ADDRESS, RANGE_ADDRESS))


def is_in_a_sheet(snapshot: Snapshot) -> bool:
    """Whether a field shows which cells are selected: one, some ("A2:C2"), a whole row ("1:1") or a column ("B:B")."""
    return any(holds_an_address(element) for element in snapshot.elements)


def is_cell_editor(element: Element, snapshot: Snapshot | None) -> bool:
    """Whether a text area with no name belongs to a sheet of a page, where it edits the current cell.

    A form may hold a code written as an address too, so the keyboard has to be in the cells already.
    """
    if element.kind != "textarea" or element.label or not element.in_web or snapshot is None or strictness.is_strict():
        return False

    is_in_the_cells = any(other.focused and _edits_the_same_cell(other, element) for other in snapshot.elements)

    return is_in_the_cells and any(holds_an_address(other) for other in snapshot.elements)


def _edits_the_same_cell(holder: Element, area: Element) -> bool:
    """Whether what has the keyboard is the grid, or the editor of the cell whose text the area shows."""
    if not holder.in_web:
        return False
    if holder.kind != "textarea":
        return holder.kind in GRID_KINDS
    if holder.label:
        return CELL_ADDRESS.fullmatch(holder.label) is not None

    return holder.value.strip() in ("", area.value.strip())
