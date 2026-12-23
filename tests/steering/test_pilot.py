from __future__ import annotations

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from runtime.steering.enums import Outcome
from runtime.steering.pilot import Pilot
from tests.steering.worlds import FRAME, Crawler, Kind, Tally, piloted, play

SMALL_AND_STEADY = Kind()
LARGE_CELLS = Kind(cell=20, speed=160)
SLOW_KEYS = Kind(speed=160, key_lag=0.1)
EMPTY = Kind(has_blocks=False)
THINKING_IN_SECONDS = 1.5


def target_of(world: Crawler, eyes: object) -> tuple[float, float]:
    x, y = world.center_of(world.target)

    return eyes.pixel_of((FRAME[0] + x, FRAME[1] + y))


@pytest.mark.parametrize("kind", [SMALL_AND_STEADY, LARGE_CELLS, SLOW_KEYS], ids=["small", "large", "slow-keys"])
def test_it_gets_to_every_target_between_the_walls_and_lives_while_the_planner_thinks(kind: Kind) -> None:
    tally = Tally()
    play(kind, 2, targets=3, thinking=THINKING_IN_SECONDS, tally=tally)

    assert (tally.reached, tally.tried, tally.died, tally.died_after, tally.lies) == (3, 3, 0, 0, 0)


def test_it_never_sends_the_key_that_turns_back() -> None:
    back = {"up": "down", "down": "up", "left": "right", "right": "left"}
    world = play(SMALL_AND_STEADY, 3, targets=2, thinking=THINKING_IN_SECONDS, tally=Tally())

    assert world.sent and all(back[one] != other for one, other in zip(world.sent, world.sent[1:], strict=False))


def test_a_point_with_nothing_drawn_at_it_is_reached_too() -> None:
    world = Crawler(EMPTY, 4)
    pilot, eyes = piloted(world)

    ended = pilot.take_to(eyes.pixel_of((FRAME[0] + 520, FRAME[1] + 300)))

    x, y = world.center_of(world.body[0])
    assert ended.outcome is Outcome.REACHED and abs(x - 520) <= 16 and abs(y - 300) <= 16


def test_a_target_that_touches_a_wall_is_reached_from_a_point_read_on_the_wall() -> None:
    world = Crawler(replace(EMPTY, target_cells=3), 13)
    world.target = (world.columns - 2, 30)
    pilot, eyes = piloted(world)
    x, y = target_of(world, eyes)

    assert pilot.take_to((x + 7, y - 4)).outcome is Outcome.REACHED and world.eaten == 1


def test_nothing_is_sent_where_nothing_moves() -> None:
    world = Crawler(EMPTY, 5)
    world.is_dead = True
    pilot, _ = piloted(world)

    assert pilot.take_to((200.0, 100.0)).outcome is Outcome.NOTHING and world.sent == []


def test_a_stop_ends_it_before_the_next_key() -> None:
    world = Crawler(EMPTY, 6)
    pilot, eyes = piloted(world, halted=lambda: Outcome.STOPPED if world.clock.now > 101.0 else None)

    ended = pilot.take_to(target_of(world, eyes))
    sent = len(world.sent)
    pilot.keep(THINKING_IN_SECONDS)

    assert ended.outcome is Outcome.STOPPED and len(world.sent) == sent


def test_what_does_not_answer_to_the_keys_is_told_and_left_alone() -> None:
    world = Crawler(replace(EMPTY, key_lag=60.0, speed=60.0), 7)
    pilot, eyes = piloted(world)

    ended = pilot.take_to(target_of(world, eyes))

    assert ended.outcome is Outcome.DEAF and len(world.sent) <= 5


def test_a_target_that_goes_away_before_is_not_told_as_reached() -> None:
    world = Crawler(EMPTY, 8)
    pilot, eyes = piloted(world)
    point, first = target_of(world, eyes), world.target
    draw = world.draw

    def draw_and_move() -> object:
        if world.clock.now > 101.0 and world.target == first:
            world.target = (first[0] + 20) % world.columns, first[1]
        return draw()

    world.draw = draw_and_move

    assert pilot.take_to(point).outcome is Outcome.GONE


def test_it_is_found_again_after_a_while_with_no_look_at_it() -> None:
    world = Crawler(replace(EMPTY, speed=60.0), 10)
    pilot, eyes = piloted(world)
    pilot.take_to(target_of(world, eyes))
    world.clock.now += 1.0

    assert pilot.take_to(target_of(world, eyes)).outcome is Outcome.REACHED and world.eaten == 2


def test_of_two_that_move_the_one_that_turns_with_the_keys_is_steered() -> None:
    world = Crawler(EMPTY, 12)
    pilot, eyes = piloted(world)
    draw = world.draw

    def draw_both() -> Image.Image:
        image = draw()
        left = 130 + (world.clock.now - 100) * 90 % 700
        ImageDraw.Draw(image).rectangle((left, 590, left + 60, 599), fill=(255, 255, 0))
        return image

    world.draw = draw_both

    assert pilot.take_to(target_of(world, eyes)).outcome is Outcome.REACHED and world.eaten == 1


@pytest.mark.parametrize(("sent", "is_kept"), [("same", True), ("other", False)])
def test_only_what_goes_the_way_of_the_last_key_is_kept_safe_with_no_line_that_steers(sent: str, is_kept: bool) -> None:
    world = Crawler(EMPTY, 14)
    pilot, _ = piloted(world)
    pilot.last_way = world.way if sent == "same" else (world.way[1], world.way[0])

    pilot.keep(12.0)

    assert bool(world.sent) is is_kept and not (is_kept and world.is_dead)


def test_a_new_pilot_has_nothing_to_keep() -> None:
    world = Crawler(EMPTY, 9)
    pilot, _ = piloted(world)

    assert isinstance(pilot, Pilot) and pilot.keep(THINKING_IN_SECONDS).front is None and world.sent == []
