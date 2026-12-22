from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.moving.drift import Drift
from tests.moving.fakes import scene, view

Box = tuple[float, float, float, float]
EVERY = 0.2


def watched(draw: Callable[[float], tuple[Box, ...]], seconds: float) -> Drift:
    drift = Drift()
    drift.begin(view(scene(*draw(0.0)), 0.0))
    for number in range(1, round(seconds / EVERY) + 1):
        at = number * EVERY
        drift.saw(view(scene(*draw(at)), at))

    return drift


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


def small_and_slow(at: float) -> tuple[Box, ...]:
    return ((300 + 20 * at, 320, 20, 9),)


@pytest.mark.parametrize(("draw", "goes_on"), [
    (crawling, True), (small_and_slow, True), (lambda at: (), False), (ended_animation, False)])
def test_a_window_that_was_moving_goes_on_until_it_is_still(draw: Callable[[float], tuple[Box, ...]], goes_on: bool) -> None:
    assert watched(draw, 2.8).goes_on() is goes_on
