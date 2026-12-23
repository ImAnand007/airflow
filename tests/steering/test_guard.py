from __future__ import annotations

import time
from threading import Event, Timer

import pytest
from PIL import Image

from runtime.steering.enums import Outcome
from runtime.steering.eyes import Eyes
from runtime.steering.guard import Guard
from tests.moving.fakes import Clock
from tests.steering.worlds import FRAME


def test_a_stop_is_heard_while_the_window_does_not_say_whether_it_is_in_front() -> None:
    clock, stop, never = Clock(), Event(), Event()
    guard = Guard(stop.is_set, lambda: never.wait(3.0), clock)
    assert guard() is None
    clock.now += 1.0
    Timer(0.05, stop.set).start()

    began = time.monotonic()
    outcome = guard()
    never.set()

    assert outcome is Outcome.STOPPED and time.monotonic() - began < 1.0


def test_a_window_that_cannot_be_asked_about_is_lost() -> None:
    clock = Clock()

    def fails() -> bool:
        raise ValueError("the window is gone")

    guard = Guard(lambda: False, fails, clock)
    guard()
    clock.now += 1.0

    assert guard() is Outcome.LOST


class GoneScreen:
    """A screen whose window went away between the check and the capture."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def capture_part(self, number: int, part: tuple[float, ...]) -> object:
        raise self.error


@pytest.mark.parametrize("error", [OSError("no window"), RuntimeError("no image"), ValueError("no size")])
def test_a_capture_that_fails_is_a_look_that_was_missed(error: Exception) -> None:
    assert Eyes(GoneScreen(error), 42, FRAME, Clock()).look() is None


class ShrunkScreen:
    """A screen whose window shrank to nothing right before the capture."""

    def capture_part(self, number: int, part: tuple[float, ...]) -> object:
        self.image, self.pixels = Image.new("RGB", (1, 1)), self
        return self

    def pointer_fitted_picture(self, image: Image.Image, frame: list[float], size: tuple[int, int]) -> Image.Image:
        return image


def test_a_picture_of_another_size_is_a_look_that_was_missed() -> None:
    assert Eyes(ShrunkScreen(), 42, FRAME, Clock()).look() is None
