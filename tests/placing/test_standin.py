from __future__ import annotations

from dataclasses import replace

from runtime.placing.enums import Outcome
from runtime.placing.standin import StandIn
from tests.placing.worlds import SHAPES, Kind, Stack, placed_on

STEADY = Kind()


def stand_in_for(world: Stack) -> StandIn:
    placer, _ = placed_on(world)
    placer.look_for(3.0)

    return StandIn(placer)


def test_what_no_line_comes_in_time_for_is_placed_and_leaves_the_pile_low() -> None:
    world = Stack(replace(STEADY, rows_a_second=6.0), 11)
    stand_in = stand_in_for(world)

    stand_in.keep(20.0, lambda: False)

    assert not world.is_over and stand_in.placed >= 5 and world.rows_gone >= 1


def test_it_waits_for_a_line_that_can_still_come_in_time_and_not_for_one_that_cannot() -> None:
    placed = []
    for seconds in (0.5, 6.0):
        world = Stack(STEADY, 12)
        stand_in = stand_in_for(world)
        stand_in.line_at = world.clock.now + seconds
        stand_in.keep(0.7, lambda: False)
        placed.append(stand_in.placed)

    assert placed[0] == 0 and placed[1] >= 1


def test_it_ends_once_the_next_line_came() -> None:
    world = Stack(STEADY, 12)

    stand_in_for(world).keep(20.0, lambda: True)

    assert world.sent == []


def test_nothing_is_let_go_before_a_key_was_seen_to_move_it() -> None:
    world = Stack(replace(STEADY, filled_rows=0), 13)
    world.shape = SHAPES[2]
    world.pile[-2:] = True
    world.pile[-2:, 4:6] = False
    stand_in = stand_in_for(world)

    ended = stand_in.place()

    assert world.sent[0] in ("left", "right") and ended.outcome is Outcome.LANDED and world.landed[0][1] != 4


def test_what_does_not_answer_to_the_keys_is_not_tried_again() -> None:
    world = Stack(replace(STEADY, key_lag=60.0), 14)
    stand_in = stand_in_for(world)

    stand_in.keep(20.0, lambda: False)

    assert stand_in.placed == 0 and "space" not in world.sent and len(world.sent) <= 12
