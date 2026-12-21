from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import relevance
from runtime.relevance.grid import MOST_CELLS, cells
from runtime.snapshot import Element, Projection, Snapshot

APP = {"name": "Browser", "bundle_id": "org.example.browser"}
PLANNER = Projection(values=True)
SIDE = 50.0


def grid(rows: int, columns: int, name: str = "empty", gap: float = 0.0, **changes: object) -> list[Element]:
    step = SIDE + gap

    return [Element(row * columns + column + 1, "AXButton", "button", name,
                    frame=[100 + step * column, 100 + step * row, SIDE, SIDE], **{"in_web": True, **changes})
            for row in range(rows) for column in range(columns)]


def kept(elements: list[Element]) -> int:
    snapshot = Snapshot(APP, "Page", elements=elements)
    assert relevance.is_large(snapshot, PLANNER)

    return sum(line.startswith("#") for line in relevance.render(snapshot, PLANNER, "play").splitlines())


@pytest.mark.parametrize("name", ["empty", "♟", ""])
def test_every_square_of_a_board_reaches_the_planner(name: str) -> None:
    assert kept(grid(8, 8, name)) == 64


def test_the_pieces_left_on_a_board_are_all_cells() -> None:
    pieces = [piece for piece in grid(8, 8) if piece.id in {1, 2, 5, 12, 20, 21, 35, 44, 61, 63}]

    assert cells(pieces) == {piece.id for piece in pieces}


@pytest.mark.parametrize("elements", [
    grid(64, 1), grid(1, 64), grid(8, 8, gap=SIDE), grid(8, 8, in_web=False), grid(8, 8, offscreen=True),
    grid(MOST_CELLS // 5, 6),
])
def test_repeated_names_out_of_a_grid_are_still_cut(elements: list[Element]) -> None:
    assert cells(elements) == frozenset()
    assert kept(elements) == 2


def test_different_names_without_a_word_are_not_the_same_name() -> None:
    glyphs = [Element(index + 1, "AXButton", "button", chr(0x2654 + index % 12)) for index in range(66)]

    assert kept(glyphs) == 24


@pytest.mark.parametrize(("boards", "squares"), [(2, 162), (3, 2)])
def test_the_grids_of_a_page_leave_room_for_its_other_controls(boards: int, squares: int) -> None:
    cells_of_all = [replace(cell, frame=[*cell.frame[:2], SIDE + board, SIDE + board])
                    for board in range(boards) for cell in grid(9, 9)]
    field = Element(0, "AXTextField", "textfield", "Message", frame=[0, 900, 300, 30], in_web=True, focused=True)
    elements = [replace(element, id=number) for number, element in enumerate([*cells_of_all, field], 1)]

    assert kept(elements) == squares + 1
