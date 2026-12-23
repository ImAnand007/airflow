from __future__ import annotations

import random

import numpy
import pytest

from runtime.actionwords import COLORS
from runtime.reacting.colors import share_of
from runtime.reacting.enums import Outcome
from runtime.reacting.schema import Senses
from runtime.reacting.turning import Turning
from runtime.steering.schema import Look
from tests.moving.fakes import Clock

RED, GREEN, WHITE = (206, 38, 54), (75, 219, 106), (250, 250, 250)


class Light:
    """A surface with something written on it that turns green now and then, and red after a click.

    What a click before left of its color is still drawn for a moment, when a click on it comes too soon.
    """

    def __init__(self, turns: list[float], left_for: float = 0.0) -> None:
        self.clock, self.chance = Clock(), random.Random(3)
        self.left_until = self.clock.now + left_for
        self.waits, self.green_at = turns, None
        self.good, self.bad, self.delays = 0, 0, []
        self._wait()

    def _wait(self) -> None:
        self.green_at = self.clock.now + self.waits.pop(0) if self.waits else None

    def is_green(self) -> bool:
        return self.green_at is not None and self.clock.now >= self.green_at

    def look(self) -> Look:
        seconds = self.chance.uniform(0.03, 0.06)
        self.clock.now += seconds / 2
        is_drawn_green = self.is_green() or self.clock.now < self.left_until
        colors = numpy.full((32, 32, 3), GREEN if is_drawn_green else RED, numpy.int16)
        colors[12:20, 4:28] = WHITE
        self.clock.now += seconds / 2

        return Look(self.clock.now - seconds / 2, colors)

    def click(self, _: tuple[float, float]) -> bool:
        if self.is_green():
            self.good += 1
            self.delays.append(self.clock.now - self.green_at)
            self._wait()
        else:
            self.bad += 1
        self.clock.now += 0.024

        return True


def turning(light: Light, times: int) -> Turning:
    senses = Senses(light.look, light.click, lambda _: True, light.clock, light.clock.pump, lambda: None)

    return Turning(senses, "green", times)


def test_it_clicks_each_time_that_the_surface_turns_and_never_before() -> None:
    light = Light([1.2, 2.7, 0.6, 3.1, 1.9])

    ended = turning(light, 5).run()

    assert (ended.outcome, light.good, light.bad) == (Outcome.DONE, 5, 0)
    assert max(light.delays) <= 0.1 and ended.usual_delay_in_seconds <= 0.1


class Button(Light):
    """A button on a white page, which is lower than what is looked at around its middle."""

    def __init__(self, height_in_points: int, turns: list[float]) -> None:
        self.rows = height_in_points // 4               # above and below its middle, at two points a pixel
        super().__init__(turns)

    def look(self) -> Look:
        look = super().look()
        color = look.colors[0, 0].copy()
        look.colors[:] = WHITE
        look.colors[16 - self.rows:16 + self.rows] = color
        look.colors[14:18, 10:22] = WHITE

        return look


@pytest.mark.parametrize("height_in_points", [24, 28, 32, 36, 44])
def test_a_low_button_is_clicked_as_soon_as_it_turns_too(height_in_points: int) -> None:
    button = Button(height_in_points, [1.2, 2.7])

    ended = turning(button, 2).run()

    assert (ended.outcome, button.good, button.bad) == (Outcome.DONE, 2, 0)


def test_the_color_a_click_before_it_left_is_not_taken_for_a_turn() -> None:
    light = Light([1.5], left_for=0.2)

    ended = turning(light, 1).run()

    assert (ended.clicked, light.good, light.bad) == (1, 1, 0)


def test_a_surface_that_has_the_color_already_is_clicked_after_a_moment() -> None:
    light = Light([0.0])

    ended = turning(light, 1).run()

    assert light.good == 1 and ended.usual_delay_in_seconds is None


def test_it_ends_when_the_color_never_comes() -> None:
    light = Light([])

    assert turning(light, 1).run().outcome is Outcome.NOTHING and light.bad == 0


@pytest.mark.parametrize(("name", "color"), [
    ("red", RED), ("green", GREEN), ("green", (34, 139, 34)), ("blue", (43, 135, 209)), ("yellow", (255, 221, 0)),
    ("orange", (255, 140, 0)), ("purple", (128, 0, 128)), ("pink", (255, 105, 180)), ("white", WHITE),
    ("gray", (128, 128, 128)), ("black", (20, 20, 24))])
def test_each_word_covers_what_a_person_calls_by_it(name: str, color: tuple[int, int, int]) -> None:
    colors = numpy.full((8, 8, 3), color, numpy.int16)

    assert share_of(name, colors) == 1.0
    if name not in {"purple", "pink"}:       # these two share the magentas
        assert [other for other in COLORS if share_of(other, colors)] == [name]
