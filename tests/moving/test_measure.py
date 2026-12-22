from __future__ import annotations

import math
import random
from collections.abc import Callable

import pytest

from runtime.moving.measure import movers_in
from runtime.moving.reel import Reel
from runtime.moving.schema import Mover
from tests.moving.fakes import scene, view

Box = tuple[float, float, float, float]
Draw = Callable[[float], tuple[Box, ...]]
EVERY = 0.2


def measured(draw: Draw, seconds: float, every: float = EVERY) -> tuple[Mover, ...]:
    reel = Reel()
    for number in range(round(seconds / every) + 1):
        reel.keep(view(scene(*draw(number * every)), number * every))

    return movers_in(reel.shots())


def crawling(at: float) -> tuple[Box, ...]:
    return ((350, 200 + 120 * at, 8, 40),)


def falling(at: float) -> tuple[Box, ...]:
    return ((600, 200 + 30 * int(at / 0.45), 60, 60),)


def turning(at: float) -> tuple[Box, ...]:
    return ((350, 200 + 120 * at, 8, 40),) if at < 1 else ((350 + 120 * (at - 1), 352, 40, 8),)


def stopped(at: float) -> tuple[Box, ...]:
    return crawling(min(at, 1.0))


def clock(at: float) -> tuple[Box, ...]:
    return ((900, 20, 8 + 3 * (int(at) % 5), 14),)


def flickering(at: float) -> tuple[Box, ...]:
    return ((400, 300, 60, 60),) if round(at / EVERY) % 2 else ()


def scrolling(at: float) -> tuple[Box, ...]:
    return tuple((100 + 150 * number % 1200, (97 * number - 200 * at) % 860, 90, 12) for number in range(12))


def circling(at: float) -> tuple[Box, ...]:
    return ((640 + 60 * math.cos(6 * at), 400 + 60 * math.sin(6 * at), 14, 14),)


def scattered(at: float) -> tuple[Box, ...]:
    chance = random.Random(round(at / EVERY))

    return ((chance.randint(100, 1200), chance.randint(100, 800), 20, 20),)


def test_what_crawls_is_measured_with_its_front_its_size_and_its_speed() -> None:
    mover, = measured(crawling, 1.8)

    assert mover.velocity[0] == 0 and mover.velocity[1] == pytest.approx(120, rel=0.05) and not mover.goes_in_steps
    assert mover.front == pytest.approx((354, 200 + 120 * 1.8 + 40), abs=3)
    assert mover.size == pytest.approx((8, 40), abs=3)
    assert mover.front_at(2.8)[1] == pytest.approx(200 + 120 * 2.8 + 40, abs=8)


def test_what_falls_in_steps_is_measured_as_it_goes_on_the_whole() -> None:
    mover, = measured(falling, 2.4)

    assert mover.velocity == (0, pytest.approx(30 / 0.45, rel=0.12)) and mover.goes_in_steps


def test_what_goes_aslant_is_measured_along_its_way() -> None:
    mover, = measured(lambda at: ((200 + 200 * at, 300 + 150 * at, 20, 20),), 1.6)

    assert mover.velocity == (pytest.approx(200, rel=0.05), pytest.approx(150, rel=0.05))


def test_a_bar_that_grows_goes_as_fast_as_its_end() -> None:
    mover, = measured(lambda at: ((200, 500, 100 + 80 * at, 20),), 2.4)

    assert mover.velocity == (pytest.approx(80, rel=0.08), 0)
    assert mover.front[0] == pytest.approx(300 + 80 * 2.4, abs=4)


def test_what_turned_is_measured_from_its_turn_on() -> None:
    mover, = measured(turning, 1.8)

    assert mover.velocity == (pytest.approx(120, rel=0.08), 0)


@pytest.mark.parametrize("draw", [stopped, clock, flickering, scrolling, circling, scattered, lambda at: ()])
def test_nothing_is_said_of_what_does_not_go_steadily_from_place_to_place(draw: Draw) -> None:
    assert measured(draw, 2.4) == ()


def test_too_few_views_say_nothing() -> None:
    assert measured(crawling, 0.4) == ()


def test_a_few_things_are_told_apart_and_the_most_are_left_out() -> None:
    movers = measured(lambda at: tuple((100 + 150 * number + (30 + 25 * number) * at, 100 + 120 * number, 24, 24)
                                       for number in range(5)), 1.8)

    assert len(movers) == 3 and len({round(mover.velocity[0] / 10) for mover in movers}) == 3


def test_a_view_of_another_size_starts_the_measure_over() -> None:
    reel = Reel()
    for number in range(8):
        reel.keep(view(scene(*crawling(number * EVERY)), number * EVERY))

    reel.keep(view(scene().resize((900, 600)), 1.8))

    assert len(reel.shots()) == 1


def test_a_view_that_comes_late_is_kept_in_the_order_of_its_moment() -> None:
    reel = Reel()
    for at in (1.0, 1.4, 1.2, 9.0, 8.8):
        reel.keep(view(scene(), at))

    assert [shot.at for shot in reel.shots()] == [8.8, 9.0]
