from __future__ import annotations

from collections.abc import Callable

import numpy
import pytest

from runtime.moving.already import has_passed, heading_to, since_the_picture
from runtime.moving.change import Change
from runtime.moving.enums import Ending
from runtime.moving.pace import Pace
from runtime.moving.reel import Reel, Shot
from runtime.moving.schema import Mover
from runtime.moving.trap import Trap
from tests.moving.fakes import Clock, scene, view

SIDE = 16
PLACE = (342.0, 592.0, 16.0, 16.0)
LOOK_IN_SECONDS = 0.03
Look = Callable[[float], numpy.ndarray | None]


def place(color: tuple[int, int, int] = (20, 20, 20), *, columns: slice = slice(0, 0),
          drawn: tuple[int, int, int] = (250, 40, 40)) -> numpy.ndarray:
    """One look at a place of one color, with some of its columns drawn in another."""
    seen = numpy.full((SIDE, SIDE, 3), color, dtype=numpy.int16)
    seen[:, columns] = drawn

    return seen


def waited(look: Look, *, has_carets: bool = True, is_visited: bool = False, longest: float = 5.0,
           is_same_window: Callable[[], bool] = lambda: True) -> tuple[Ending, float]:
    """How a wait for a place ends, and after how long, on a clock that only the looks and the pauses move."""
    clock = Clock()
    began = clock.now

    def one_look() -> numpy.ndarray | None:
        clock.now += LOOK_IN_SECONDS
        return look(clock.now - began)

    trap = Trap(one_look, is_same_window, Change(has_carets=has_carets, is_visited=is_visited),
                Pace(clock, clock, lambda: False))
    trap.arm()

    return trap.spring(longest), clock.now - began


def test_a_change_is_seen_within_one_look_and_one_pause() -> None:
    ending, seconds = waited(lambda at: place(columns=slice(0, 8)) if at >= 2.0 else place())

    assert ending is Ending.CAME and 2.0 <= seconds <= 2.0 + 2 * LOOK_IN_SECONDS + 0.02


def test_two_lights_as_bright_as_each_other_are_told_apart() -> None:
    ending, _ = waited(lambda at: place((0, 130, 0)) if at >= 1.0 else place((255, 0, 0)))

    assert ending is Ending.CAME


@pytest.mark.parametrize("look", [
    lambda at: place(),
    lambda at: place(columns=slice(7, 9)) if int(at / 0.5) % 2 else place(),
    lambda at: place((20 + int(at * 40) % 9,) * 3),
])
def test_a_caret_that_blinks_and_what_the_compression_leaves_are_no_change(look: Look) -> None:
    ending, seconds = waited(look)

    assert ending is Ending.NEVER and seconds == pytest.approx(5.0, abs=0.2)


def test_what_is_at_the_place_already_has_to_leave_before_anything_comes() -> None:
    def leaving_then_coming(at: float) -> numpy.ndarray:
        return place(columns=slice(0, SIDE)) if at < 0.6 or at >= 2.0 else place()

    ending, seconds = waited(leaving_then_coming, has_carets=False, is_visited=True)

    assert ending is Ending.CAME and seconds >= 2.0


def test_what_goes_by_as_the_wait_begins_is_not_what_it_waits_for() -> None:
    def going_by(at: float) -> numpy.ndarray:
        left = int((at if at < 1.0 else at - 2.0) * 40)
        return place(columns=slice(left, left + 6)) if at < 0.4 or at >= 2.0 else place()

    ending, seconds = waited(going_by, has_carets=False)

    assert ending is Ending.CAME and seconds >= 2.0


def test_a_place_that_never_rests_says_nothing() -> None:
    turns = iter(range(10_000))

    ending, seconds = waited(lambda at: place((90 * (next(turns) % 3),) * 3), has_carets=False)

    assert ending is Ending.RESTLESS and seconds < 2.0


def test_another_window_or_no_view_of_it_ends_the_wait() -> None:
    answers = iter([True] * 5 + [False] * 5)

    assert waited(lambda at: place(), is_same_window=lambda: next(answers))[0] is Ending.LOST
    assert waited(lambda at: None)[0] is Ending.UNSEEN


def test_one_look_that_fails_does_not_end_the_wait() -> None:
    ending, _ = waited(lambda at: None if 1.0 < at < 1.04 else place(columns=slice(0, 8)) if at >= 2.0 else place())

    assert ending is Ending.CAME


def shots(draw: Callable[[float], tuple[tuple[float, float, float, float], ...]], seconds: float) -> list[Shot]:
    reel = Reel()
    for number in range(round(seconds / 0.2) + 1):
        reel.keep(view(scene(*draw(number * 0.2)), number * 0.2))

    return reel.shots()


def test_what_came_after_the_picture_has_come_and_what_went_by_has_passed() -> None:
    def crossing(at: float) -> tuple[tuple[float, float, float, float], ...]:
        return ((100 + 200 * at, 596, 40, 8),)

    came = since_the_picture(shots(crossing, 1.2), 0.4, PLACE, is_moving=True)
    passed = since_the_picture(shots(crossing, 2.0), 0.4, PLACE, is_moving=True)
    still_there = since_the_picture(shots(lambda at: ((340, 590, 30, 30),) if at > 1.5 else (), 2.4), 2.0, PLACE,
                                    is_moving=True)

    assert (came.ending, passed.ending) == (Ending.CAME, Ending.PASSED)
    assert still_there.ending is None and still_there.is_visited


def test_a_quiet_place_that_differs_from_the_picture_has_changed() -> None:
    lit = shots(lambda at: ((330, 580, 40, 40),) if at > 0.5 else (), 1.0)

    assert since_the_picture(lit, 0.0, PLACE, is_moving=False).ending is Ending.CAME
    assert since_the_picture(lit, 0.8, PLACE, is_moving=False).ending is None


def test_a_point_behind_what_moves_is_passed_and_one_ahead_is_not() -> None:
    mover = Mover(front=(350.0, 440.0), size=(8.0, 40.0), velocity=(0.0, 120.0), at=10.0)

    assert has_passed((mover,), (350.0, 510.0), 8.0, now=10.9)
    assert not has_passed((mover,), (350.0, 510.0), 8.0, now=10.6)
    assert not has_passed((mover,), (500.0, 100.0), 8.0, now=10.6)
    assert heading_to((mover,), (350.0, 700.0), 8.0, now=10.6) is mover
    assert heading_to((mover,), (420.0, 700.0), 8.0, now=10.6) is None
