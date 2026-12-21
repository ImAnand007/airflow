from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from vendor.opendive.mac.tree import has_area

from ..placed import WINDOW_ROLE
from ..snapshot import Element

FEWEST_LINES = 3                # rows, and columns, that make a grid
FEWEST_CELLS, MOST_CELLS = 9, 100
TOUCHING = 1.5                  # how far apart two neighbours may start, in sizes of a cell


def cells(elements: Iterable[Element]) -> frozenset[int]:
    """The ids of the elements of a page that form a grid of touching cells of one size.

    A cell is told apart by its place and not by its name, so a repeated name there is not a
    repeated thing.
    """
    by_size: dict[tuple[int, int], list[Element]] = defaultdict(list)
    for element in elements:
        if element.in_web and not element.offscreen and has_area(element.frame):
            by_size[round(element.frame[2]), round(element.frame[3])].append(element)

    return frozenset(cell.id for size, group in by_size.items() if _is_grid(size, group) for cell in group)


def place_cells(elements: list[Element], window: dict) -> None:
    """Give each cell of a grid its place when cells share a name, by the rulers of the window's picture."""
    frame = window.get("frame")
    if window.get("role") != WINDOW_ROLE or not has_area(frame):
        return

    grid = cells(elements)
    found = [element for element in elements if element.id in grid]
    if len({cell.label for cell in found}) == len(found):
        return

    for cell in found:
        left, top, width, height = cell.frame
        cell.place = round(left + width / 2 - frame[0]), round(top + height / 2 - frame[1])


def _is_grid(size: tuple[int, int], group: list[Element]) -> bool:
    if not FEWEST_CELLS <= len(group) <= MOST_CELLS:
        return False

    return all(_touch({round(cell.frame[axis]) for cell in group}, size[axis]) for axis in (0, 1))


def _touch(starts: set[int], side: int) -> bool:
    """Whether these starts are several lines of cells, some of them next to each other."""
    ordered = sorted(starts)
    steps = [after - before for before, after in zip(ordered, ordered[1:]) if after - before >= side / 2]

    return len(steps) >= FEWEST_LINES - 1 and min(steps) <= side * TOUCHING
