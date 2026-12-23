from __future__ import annotations

import random

import numpy
import pytest

from runtime.placing.fits import fits, fits_of_two
from runtime.placing.pile import gaps, heights, lands_at, without_full_rows
from runtime.placing.plan import plan_for
from runtime.placing.schema import Piece, Scene, turned, turns_between
from tests.placing.worlds import SHAPES, shape_of

BAR, CORNER = shape_of("####"), shape_of("#..", "###")


def pile_of(*rows: str, high: int = 20) -> numpy.ndarray:
    drawn = [[mark == "#" for mark in row] for row in rows]

    return numpy.array([[False] * len(rows[0])] * (high - len(rows)) + drawn, dtype=bool)


def test_a_quarter_turn_goes_to_the_right_and_four_bring_it_back() -> None:
    assert turned(CORNER) == shape_of("##", "#.", "#.") and turned(CORNER, 4) == CORNER
    assert turns_between(CORNER, turned(CORNER, 3)) == 3 and turns_between(CORNER, BAR) is None


def test_heights_and_covered_cells_are_those_of_the_columns() -> None:
    pile = pile_of("#...", "#.##", "..##")

    assert heights(pile) == [3, 0, 2, 2] and gaps(pile) == 1


def test_the_place_that_fills_rows_with_no_gap_comes_first() -> None:
    pile = pile_of("#########.", "#########.", "#########.", "#########.")

    best = fits(pile, BAR, 3, 0)[0]

    assert (best.column, best.turns, best.rows_gone, best.gaps_made) == (9, 1, 4, 0) and not best.after.any()


def test_a_place_behind_something_higher_than_the_row_it_is_at_is_not_offered() -> None:
    pile = pile_of("...#......", *["...#......"] * 9)

    assert all(fit.column > 3 for fit in fits(pile, CORNER, 5, 12))
    assert {0, 1} & {fit.column for fit in fits(pile, CORNER, 5, 0)}


def test_the_first_place_is_chosen_with_the_one_after_it_in_mind() -> None:
    pile = pile_of("########..", "########..")

    first, second = fits_of_two(pile, (CORNER, 3, 0), (shape_of("##", "##"), 4, 0), 34)[0]

    assert second is not None and first.rows_gone + second.rows_gone == 2


@pytest.mark.parametrize("seed", range(4))
def test_always_taking_the_first_place_clears_rows_of_a_pile_with_gaps(seed: int) -> None:
    chance = random.Random(seed)
    pile = numpy.zeros((20, 10), dtype=bool)
    pile[15:] = [[chance.random() < 0.65 for _ in range(10)] for _ in range(5)]
    pile, _ = without_full_rows(pile)
    cleared, following = 0, chance.choice(SHAPES)
    for _ in range(20):
        shape, following = following, chance.choice(SHAPES)
        best, _ = fits_of_two(pile, (shape, 3, 5), (following, 3, 5), 12)[0]
        pile, cleared = best.after, cleared + best.rows_gone

    assert cleared >= 3 and max(heights(pile)) <= 12


def test_a_plan_offers_only_what_is_still_within_reach_when_its_line_runs() -> None:
    pile = pile_of(*["......#..."] * 12)
    scene = Scene(0.0, pile, Piece(CORNER, 3, 1.0))

    soon, late = plan_for(scene, None, 1.0), plan_for(scene, None, 9.0)

    assert any(fit.column > 6 for fit, _ in soon.places) and all(fit.column < 6 for fit, _ in late.places)
    assert lands_at(pile, CORNER, 3, 1) == 18
