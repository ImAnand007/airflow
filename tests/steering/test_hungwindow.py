from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, nullcontext

import pytest

from runtime.placing.keeper import Keeper as PlacingKeeper
from runtime.placing.standin import StandIn
from runtime.steering import guard
from runtime.steering.enums import Outcome
from runtime.steering.eyes import Eyes
from runtime.steering.guard import Guard
from runtime.steering.limits import (LONGEST_ASKING_IN_SECONDS, LONGEST_WITH_NO_ANSWER_IN_SECONDS,
                                     STOP_ASKED_EVERY_IN_SECONDS)
from runtime.steering.steering import Steering, Surface
from tests.placing.worlds import Kind as StackKind
from tests.placing.worlds import Stack, placed_on
from tests.steering.test_line import WallClock
from tests.steering.worlds import FRAME, Crawler, Kind, Screen
from tests.support.waiting import wait_until

HUNG_FOR_IN_SECONDS = 20.0
LATEST_END_IN_SECONDS = 1.0      # after the stop, on a machine that is busy with something else


class Window:
    """What is in front, asked of an app that may hang."""

    def __init__(self) -> None:
        self.goes_on, self.is_asked_while_hung = threading.Event(), threading.Event()
        self.goes_on.set()

    def hang(self) -> None:
        self.goes_on.clear()

    def is_still(self) -> bool:
        if not self.goes_on.is_set():
            self.is_asked_while_hung.set()
            self.goes_on.wait(HUNG_FOR_IN_SECONDS)

        return True


class Hands:
    def __init__(self, press: Callable[[str], bool]) -> None:
        self._press = press

    def focus_acting(self) -> AbstractContextManager[object]:
        return nullcontext()


@pytest.fixture
def window() -> Iterator[Window]:
    window = Window()
    yield window

    window.goes_on.set()


def seconds_of(run: Callable[[], object]) -> float:
    began = time.monotonic()
    run()

    return time.monotonic() - began


def first_ending(guard: Guard) -> Outcome:
    while (outcome := guard()) is None:
        time.sleep(0.005)

    return outcome


def test_a_wait_for_the_window_ends_well_under_a_fifth_of_a_second_after_the_stop() -> None:
    assert 2 * STOP_ASKED_EVERY_IN_SECONDS < 0.2


def test_the_stop_is_obeyed_while_the_app_does_not_say_which_window_it_has(window: Window) -> None:
    window.hang()
    stop, stopped_at = threading.Event(), []
    guard = Guard(stop.is_set, window.is_still, time.monotonic)

    def ask_to_stop() -> None:
        stopped_at.append(time.monotonic())
        stop.set()

    threading.Timer(LONGEST_ASKING_IN_SECONDS + 0.2, ask_to_stop).start()

    assert first_ending(guard) is Outcome.STOPPED
    assert time.monotonic() - stopped_at[0] < LATEST_END_IN_SECONDS


def test_an_app_that_gives_no_answer_for_too_long_counts_as_another_window(window: Window) -> None:
    window.hang()
    guard = Guard(lambda: False, window.is_still, time.monotonic)

    waited = seconds_of(lambda: first_ending(guard))

    assert LONGEST_WITH_NO_ANSWER_IN_SECONDS - 0.2 < waited < HUNG_FOR_IN_SECONDS / 2
    assert guard() is Outcome.LOST and seconds_of(guard) < STOP_ASKED_EVERY_IN_SECONDS


def test_an_answer_that_is_an_error_counts_as_another_window() -> None:
    def broken() -> bool:
        raise RuntimeError("the app closed")

    assert first_ending(Guard(lambda: False, broken, time.monotonic)) is Outcome.LOST


def test_an_answer_that_comes_late_lets_it_go_on(window: Window) -> None:
    window.hang()
    asked = Guard(lambda: False, window.is_still, time.monotonic)
    asked()
    threading.Timer(LONGEST_ASKING_IN_SECONDS + 0.1, window.goes_on.set).start()
    time.sleep(LONGEST_ASKING_IN_SECONDS)

    assert asked() is None
    assert guard.MOST_WAITS * STOP_ASKED_EVERY_IN_SECONDS + LONGEST_ASKING_IN_SECONDS == pytest.approx(
        LONGEST_WITH_NO_ANSWER_IN_SECONDS)


def test_a_request_that_is_stopped_does_not_wait_for_what_keeps_it_safe_in_a_hung_window(window: Window) -> None:
    world = Crawler(Kind(cell=10, speed=60, has_blocks=False), 3, WallClock())
    screen, is_hung = Screen(world), threading.Event()
    eyes = Eyes(screen, 42, FRAME, time.monotonic)
    capture = world.capture

    def slow_capture() -> object:
        if threading.current_thread() is not threading.main_thread():
            is_hung.set()
            window.hang()
            window.goes_on.wait(HUNG_FOR_IN_SECONDS)
        return capture()

    world.capture = slow_capture
    stop = threading.Event()
    steering = Steering(stop.is_set, time.sleep)
    surface = Surface(eyes, window, FRAME)
    steering.was_sent("up", Hands(world.press))
    steering.watch_over(surface)
    assert is_hung.wait(5)

    kept = steering._pilot
    stop.set()
    assert seconds_of(steering.let_go) < LATEST_END_IN_SECONDS
    sent = len(world.sent)
    window.goes_on.set()

    assert steering._pilot is None
    assert not kept.senses.press("up") and kept.senses.halted() is Outcome.STOPPED
    assert len(world.sent) == sent


def test_what_places_by_itself_sends_nothing_once_it_was_left(window: Window) -> None:
    world, is_stopped = Stack(StackKind(), 12), threading.Event()
    placer, _ = placed_on(world, halted=lambda: None if window.is_still() else Outcome.LOST)
    stand_in = StandIn(placer)
    window.hang()
    keeper = PlacingKeeper(nullcontext, is_stopped.is_set)
    keeper.start(stand_in)
    assert window.is_asked_while_hung.wait(5)

    is_stopped.set()
    assert seconds_of(lambda: keeper.stop()) < LATEST_END_IN_SECONDS
    window.goes_on.set()

    assert wait_until(lambda: not keeper._thread.is_alive())
    assert not placer.senses.press("left") and world.sent == []


def test_what_ends_in_time_is_waited_for(window: Window) -> None:
    world = Stack(StackKind(), 12)
    placer, _ = placed_on(world)
    keeper = PlacingKeeper(nullcontext, lambda: False)
    keeper.start(StandIn(placer))

    assert keeper.stop() and not keeper._thread.is_alive()
