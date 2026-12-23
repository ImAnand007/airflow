from __future__ import annotations

import random
from dataclasses import replace

import numpy
import pytest

from runtime.placing.enums import Outcome
from runtime.placing.pile import lands_at
from runtime.placing.placing import MOVED_ON
from runtime.placing.schema import turned
from runtime.steering.enums import Outcome as Halt
from tests.placing.worlds import SHAPES, Kind, Stack, place_in, placed_on

STEADY = Kind()
KINDS = {
    "steady": STEADY,
    "slow-keys": Kind(key_lag=0.12, rows_a_second=8),
    "quick-keys": Kind(key_lag=0.02),
    "wide": Kind(columns=14, cell=24, rows_a_second=2),
    "wide-and-fast": Kind(columns=14, cell=24, rows_a_second=10, key_lag=0.1),
    "drawn-between-rows": Kind(is_smooth=True),
    "no-shadow-and-no-lines": Kind(has_ghost=False, has_lines=False),
    "turns-the-other-way": Kind(turns_left=True),
    "with-a-margin": Kind(margin=10, clearing=0.8),
    "not-let-go-by-a-key": Kind(lets_go=False),
}
WELL_UNDER_A_SECOND = 1.0


def low_place(world: Stack, chance: random.Random) -> tuple[int, int]:
    """A column and some turns with which what comes down now lands low."""
    turns = chance.randrange(4)
    shape = turned(world.shape, turns)
    lands = [(lands_at(world.pile, shape, column, 0) or -1, chance.random(), column)
             for column in range(world.kind.columns - len(shape[0]) + 1)]

    return max(lands)[2], turns


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_what_comes_down_lands_where_it_was_asked(kind: Kind) -> None:
    world, chance = Stack(kind, 5), random.Random(5)
    placer, eyes = placed_on(world)
    took: list[float] = []
    for _ in range(8):
        scene = placer.look_for(3.0)
        (column, turns), shape = low_place(world, chance), world.shape
        began, landed = world.clock.now, len(world.landed)
        ended = placer.place(place_in(world, eyes, column, turns))
        took.append(world.clock.now - began)

        now = [*world.landed, (world.shape, world.column, world.row)][landed]     # or it rests there, about to lock
        assert scene is not None and ended.outcome is Outcome.LANDED and now[:2] == (turned(shape, turns), column)

    is_let_go = kind.lets_go and not kind.is_smooth and kind.rows_a_second >= 4
    assert not is_let_go or sorted(took)[len(took) // 2] < WELL_UNDER_A_SECOND / 2


def test_the_next_one_is_placed_right_after_with_no_look_of_the_planner_in_between() -> None:
    world = Stack(replace(STEADY, filled_rows=0), 3)
    placer, eyes = placed_on(world)
    placer.look_for(3.0)

    first = placer.place(place_in(world, eyes, 0, 0))
    second = placer.place(place_in(world, eyes, 6, 0))

    assert [first.outcome, second.outcome] == [Outcome.LANDED] * 2
    assert [column for _, column, _ in world.landed] == [0, 6]


def test_full_rows_that_go_are_counted_and_the_pile_is_known_after_them() -> None:
    world = Stack(replace(STEADY, filled_rows=0), 4)
    world.pile[-1, 4:] = True
    world.shape = SHAPES[6]
    placer, eyes = placed_on(world)
    placer.look_for(3.0)

    ended = placer.place(place_in(world, eyes, 0, 0))

    assert (ended.outcome, ended.rows_gone, world.rows_gone) == (Outcome.LANDED, 1, 1)
    assert numpy.array_equal(placer.scene.pile, world.pile)


def test_the_shape_that_comes_next_is_read_once_one_was_seen_to_come_from_there() -> None:
    world = Stack(STEADY, 6)
    placer, eyes = placed_on(world)
    placer.look_for(3.0)
    known_first = placer.next_shape
    placer.place(place_in(world, eyes, 0, 0))
    placer.look_for(3.0)

    assert known_first is None and placer.next_shape == SHAPES[world.next]


def test_a_place_behind_something_high_is_told_as_blocked_and_nothing_is_let_go() -> None:
    world = Stack(replace(STEADY, filled_rows=0, rows_a_second=1.5), 7)
    world.pile[2:, 7] = True
    placer, eyes = placed_on(world)
    placer.look_for(3.0)
    while world.row < 3:
        world.clock.pump(0.1)
        world.go_on(world.clock.now)

    ended = placer.place(place_in(world, eyes, 8, 1))

    assert ended.outcome is Outcome.BLOCKED and "space" not in world.sent


def test_what_does_not_answer_to_the_keys_is_told_after_a_few() -> None:
    world = Stack(replace(STEADY, key_lag=60.0, filled_rows=0, rows_a_second=1.0), 8)
    placer, eyes = placed_on(world)
    placer.look_for(3.0)

    ended = placer.place(place_in(world, eyes, 0, 0))

    assert ended.outcome is Outcome.DEAF and len(world.sent) <= 8


def test_a_stop_ends_it_before_the_next_key() -> None:
    world = Stack(STEADY, 9)
    halted: list[Halt] = []
    placer, eyes = placed_on(world, halted=lambda: halted[0] if halted else None)
    placer.look_for(3.0)
    halted.append(Halt.STOPPED)

    assert placer.place(place_in(world, eyes, 0, 1)).outcome is Outcome.STOPPED and world.sent == []


def test_nothing_is_sent_where_nothing_comes_down() -> None:
    world = Stack(STEADY, 10)
    world.is_over = True
    placer, eyes = placed_on(world)

    assert placer.place(place_in(world, eyes, 0, 0)).outcome is Outcome.NOTHING and world.sent == []


def test_what_lands_by_itself_before_it_is_moved_is_told_at_once_and_the_next_one_is_left_alone() -> None:
    world = Stack(replace(STEADY, key_lag=0.12), 11)
    placer, eyes = placed_on(world)
    placer.look_for(3.0)
    while lands_at(world.pile, world.shape, world.column, world.row) != world.row:
        world.clock.pump(0.02)
        world.go_on(world.clock.now)

    ended = placer.place(place_in(world, eyes, 0, 1))

    assert ended.outcome in MOVED_ON and world.came == 2 and "space" not in world.sent


def test_a_pile_that_is_not_as_it_was_expected_is_read_again_once_something_comes_down() -> None:
    world = Stack(STEADY, 12)
    placer, _ = placed_on(world)
    placer.look_for(3.0)
    world.pile[-6, :4] = True
    world.pile[-1, :4] = False

    assert placer.look_for(2.0) is not None and numpy.array_equal(placer.scene.pile, world.pile)
