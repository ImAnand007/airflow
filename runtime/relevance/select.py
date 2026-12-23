from __future__ import annotations

from collections.abc import Iterable
from functools import partial

from ..controls import TEXT_ROLES
from ..snapshot import Element, Projection, Snapshot
from .choice import ElementChoice, choose_elements, choose_texts
from .grid import cells
from .tokens import command_words, is_named

_EDITABLE_KINDS = frozenset({"textfield", "textarea", "searchfield", "combobox", "datefield", "securefield"})
MENU_SEPARATOR = " > "
_MOST_GRID_SHARE = 0.75         # of the lines of a read, so the other controls of the page keep a place


def eligible_window_elements(snapshot: Snapshot, projection: Projection) -> list[Element]:
    """Every window element the projection would allow, before any limit or relevance cut."""
    return [element for element in snapshot.elements
            if not projection.is_skipped(element) and not projection.shows_the_picture(element)]


def eligible_menu_elements(snapshot: Snapshot, projection: Projection) -> list[Element]:
    """Every menu-bar command the projection would allow, before its limit."""
    return [element for element in snapshot.elements if projection.lists_menu(element)]


def named_menu(snapshot: Snapshot, transcript: str) -> frozenset[int]:
    """The ids of the menu-bar items whose own name the command says."""
    return named_controls((element for element in snapshot.elements if element.kind == "menu"), transcript)


def named_controls(elements: Iterable[Element], transcript: str) -> frozenset[int]:
    """The ids of the elements whose own name the command says."""
    commands = command_words(transcript)
    return frozenset(element.id for element in elements
                     if is_named(element.label.rpartition(MENU_SEPARATOR)[2], commands))


def deduplicate_texts(snapshot: Snapshot, projection: Projection) -> list[str]:
    """Visible texts in order with repeated static lines removed."""
    if projection.private:
        return []
    unique: list[str] = []
    seen: set[str] = set()
    for text in snapshot.texts:
        key = " ".join(text.split()).casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(text)
    return unique


def select_window_elements(snapshot: Snapshot, projection: Projection, transcript: str = "") -> list[Element]:
    """Window elements a large planner read keeps, within the hard limit, with open-menu items first."""
    eligible = eligible_window_elements(snapshot, projection)
    open_menu = [element for element in eligible if element.kind == "menuitem"]
    rest = [element for element in eligible if element.kind != "menuitem"]
    limit = projection.max_elements
    if limit >= 0 and len(open_menu) >= limit:
        return open_menu[:limit]

    capacity = _remaining_capacity(limit, len(open_menu))
    grid = cells(rest)
    kept_grid = grid if len(grid) <= capacity * _MOST_GRID_SHARE else frozenset()
    choice = ElementChoice(partial(_is_window_protected, kept_grid), command_words(transcript), capacity,
                           _can_rank, projection.shows_values)
    return open_menu + choose_elements(rest, choice)


def select_menu_elements(snapshot: Snapshot, projection: Projection, transcript: str = "") -> list[Element]:
    """Menu-bar items a large planner read keeps, within the hard limit, rescuing command matches."""
    candidates = eligible_menu_elements(snapshot, projection)
    choice = ElementChoice(_is_menu_protected, command_words(transcript), projection.max_menu,
                           _can_rank)
    return choose_elements(candidates, choice)


def select_texts(snapshot: Snapshot, projection: Projection, transcript: str = "") -> list[str]:
    """Visible texts a large planner read keeps, rescuing command matches and dropping repeats."""
    candidates = deduplicate_texts(snapshot, projection)
    return choose_texts(candidates, command_words(transcript), projection.max_texts)


def count_window_elements(snapshot: Snapshot, projection: Projection, transcript: str = "") -> int:
    """How many window element lines a large planner read sends."""
    return len(select_window_elements(snapshot, projection, transcript))


def _remaining_capacity(limit: int, reserved: int) -> int:
    if limit < 0:
        return limit
    return max(0, limit - reserved)


def _can_rank(element: Element) -> bool:
    return not element.secure


def _is_editable(element: Element) -> bool:
    return element.role in TEXT_ROLES or element.kind in _EDITABLE_KINDS


def _is_window_protected(grid: frozenset[int], element: Element) -> bool:
    return element.id in grid or element.focused or element.selected or _is_editable(element)


def _is_menu_protected(element: Element) -> bool:
    return element.focused or element.selected or element.marked
