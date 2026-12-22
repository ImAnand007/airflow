from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.moving.drift import Drift
from tests.moving.fakes import scene, view

Box = tuple[float, float, float, float]
EVERY = 0.2


def watched(draw: Callable[[float], tuple[Box, ...]], seconds: float) -> Drift:
    drift = Drift()
    watch(drift, draw, seconds)

    return drift


def watch(drift: Drift, draw: Callable[[float], tuple[Box, ...]], seconds: float) -> None:
    drift.begin(view(scene(*draw(0.0)), 0.0))
    for number in range(1, round(seconds / EVERY) + 1):
        at = number * EVERY
        drift.saw(view(scene(*draw(at)), at))


def crawling(at: float) -> tuple[Box, ...]:
    return ((300 + 130 * at, 320, 45, 9),)


def falling(at: float) -> tuple[Box, ...]:
    return ((600, 200 + 30 * int(at / 0.45), 90, 30),)


def caret(at: float) -> tuple[Box, ...]:
    return ((400, 300, 2, 40),) if int(at / 0.5) % 2 else ()


def clock_and_caret(at: float) -> tuple[Box, ...]:
    return ((900, 20, 8 + 3 * (int(at) % 5), 14), *caret(at))


def spinner(at: float) -> tuple[Box, ...]:
    step = round(at / EVERY) % 4
    return ((640 + 12 * (step % 2), 420 + 12 * (step // 2), 12, 12),)


def ended_animation(at: float) -> tuple[Box, ...]:
    return crawling(min(at, 0.8))


@pytest.mark.parametrize("draw", [crawling, falling])
def test_what_goes_from_place_to_place_by_itself_moves(draw: Callable[[float], tuple[Box, ...]]) -> None:
    assert watched(draw, 2.4).moves() is True


@pytest.mark.parametrize("draw", [lambda at: (), caret, clock_and_caret, spinner, ended_animation])
def test_a_quiet_window_does_not_move_by_itself(draw: Callable[[float], tuple[Box, ...]]) -> None:
    assert watched(draw, 2.8).moves() is False


def test_too_few_views_tell_nothing() -> None:
    assert watched(crawling, 0.4).moves() is None


def test_a_new_turn_forgets_what_was_seen_before_it() -> None:
    drift = watched(crawling, 2.4)

    drift.begin(view(scene(), 3.0))

    assert drift.moves() is None


def test_a_window_that_changed_its_size_is_compared_from_there_on() -> None:
    drift = watched(crawling, 2.4)

    drift.saw(view(scene().resize((900, 600)), 2.6))

    assert drift.moves() is None


def clocks_of_a_page(at: float) -> tuple[Box, ...]:
    """A clock at each side of a page, which tick at another moment."""
    return ((900, 20, 8 + 3 * (int(at) % 5), 14), (300, 60, 8 + 3 * (int(at + 0.5) % 5), 14))


def page_that_was_just_drawn(at: float) -> tuple[Box, ...]:
    return ((200, 300, 700, 300), *clocks_of_a_page(at)) if at >= 0.8 else clocks_of_a_page(at)


def video(at: float) -> tuple[Box, ...]:
    return tuple((200 + 90 * index, 300, 70, 40 + 60 * ((round(at / EVERY) + index) % 3)) for index in range(6))


@pytest.mark.parametrize(("draw", "moves"), [(page_that_was_just_drawn, False), (video, True)])
def test_a_page_that_was_drawn_once_with_its_clocks_is_not_one_that_moves(
        draw: Callable[[float], tuple[Box, ...]], moves: bool) -> None:
    drift = watched(draw, 2.8)

    assert (drift.moves(), drift.moves_after_a_turn(True)) == (moves, moves)


def small_and_slow(at: float) -> tuple[Box, ...]:
    return ((300 + 20 * at, 320, 20, 9),)


def blinking(at: float) -> tuple[Box, ...]:
    return ((900, 20, 40, 30),) if round(at / EVERY) % 2 else ()


@pytest.mark.parametrize(("draw", "goes_on"), [
    (crawling, [True, True, True]), (small_and_slow, [True, False, False]), (blinking, [False, False, False]),
    (clocks_of_a_page, [False, False, False]),
    (lambda at: (), [False, False, False]), (ended_animation, [False, False, False])])
def test_a_window_that_moved_is_given_a_second_turn_and_not_a_third(
        draw: Callable[[float], tuple[Box, ...]], goes_on: list[bool]) -> None:
    drift, is_moving, told = Drift(), True, []
    for _ in goes_on:
        watch(drift, draw, 2.8)
        is_moving = drift.moves_after_a_turn(is_moving)
        told.append(is_moving)

    assert told == goes_on
