from __future__ import annotations

import math

import pytest

from runtime import treediff
from runtime.axtree import capture
from runtime.snapshot import Projection, Snapshot
from tests.support.axfakes import CountingAX, FakeReader

PLANNER = Projection(values=True)
WINDOW, SIDE = [100, 50, 1200, 800], 50


def board(names: list[str], top: int = 150, first: list[float] | None = None, **window: object) -> Snapshot:
    """Read a page that draws one button for each name, eight in each row, the first one at `first` when given."""
    squares = [f"square {index}" for index in range(len(names))]
    nodes = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXTitle": "Board", "AXFrame": WINDOW, "AXChildren": ["web"], **window},
        "web": {"AXRole": "AXWebArea", "AXFrame": WINDOW, "AXURL": "https://example.org/", "AXChildren": squares},
    }
    for index, name in enumerate(names):
        nodes[squares[index]] = {"AXRole": "AXButton", "AXTitle": name,
                                 "AXFrame": [200 + SIDE * (index % 8), top + SIDE * (index // 8), SIDE, SIDE]}
    if first is not None:
        nodes[squares[0]]["AXFrame"] = first

    return capture(FakeReader(CountingAX(nodes)), menus=False)


def lines(snapshot: Snapshot, projection: Projection = PLANNER) -> list[str]:
    return [line for line in snapshot.render(projection).splitlines() if line.startswith("#")]


def test_squares_that_share_a_name_say_where_they_are_by_the_rulers() -> None:
    shown = lines(board(["empty"] * 31 + ["king"]))

    assert shown[0] == '#1 button "empty" at x 125 y 125'
    assert shown[9] == '#10 button "empty" at x 175 y 175'
    assert shown[31] == '#32 button "king" at x 475 y 275'


@pytest.mark.parametrize("names", [[f"key {number}" for number in range(32)], ["empty"] * 8])
def test_controls_told_apart_by_name_or_out_of_a_grid_say_no_place(names: list[str]) -> None:
    assert not any(" at x " in line for line in lines(board(names)))


@pytest.mark.parametrize("projection", [Projection(), Projection(private=True, values=True)])
def test_the_forms_without_values_say_no_place(projection: Projection) -> None:
    assert not any(" at x " in line for line in lines(board(["empty"] * 32), projection))


def test_a_board_that_only_moved_says_its_new_places() -> None:
    before, after = board(["empty"] * 32), board(["empty"] * 32, top=250)

    shown = treediff.render(treediff.diff(before, after), after)

    assert '~ #1 button "empty" at x 125 y 225' in shown and "(was: at x 125 y 125)" in shown


@pytest.mark.parametrize("frame", [[200, 150, math.inf, SIDE], [200, 150, SIDE, math.inf]])
def test_a_square_with_no_end_has_no_place_and_the_others_keep_theirs(frame: list[float]) -> None:
    shown = lines(board(["empty"] * 32, first=frame))

    assert shown[0] == '#1 button "empty"'
    assert shown[9] == '#10 button "empty" at x 175 y 175'
