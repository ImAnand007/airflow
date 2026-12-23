from __future__ import annotations

import numpy
import pytest

from runtime import ground
from runtime.reacting.enums import Outcome
from runtime.reacting.order import Order
from runtime.reacting.reacting import Hand, Reacting, Task
from runtime.steering.eyes import Eyes
from runtime.steering.steering import Surface
from tests.moving.fakes import Clock

WINDOW = (100.0, 50.0, 900.0, 600.0)
PART = (100.0, 50.0, 500.0, 600.0)
SIDE, NEAR = 50, 70
GROUND, COLOR = (40, 40, 40), (250, 240, 230)


class Leaver:
    """One thing after another that comes up near an edge and goes to the right, over it, and a click that is noted."""

    def __init__(self, edge: float, speed: float) -> None:
        self.begins, self.speed, self.clock, self.clicks = edge - WINDOW[0] - NEAR, speed, Clock(), []

    def right_side(self) -> float:
        """Of the thing, from the left side of the window."""
        return self.begins + self.speed * (self.clock.now - 100.0) % (2 * NEAR)

    def capture_part(self, number: int, part: tuple[float, ...]) -> Leaver:
        self.part, self.pixels, self.image = part, self, None

        return self

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        from PIL import Image

        right = round(self.right_side())
        colors = numpy.full((round(WINDOW[3]), round(WINDOW[2]), 3), GROUND, numpy.uint8)
        colors[300:300 + SIDE, right - SIDE:right] = COLOR
        self.clock.now += 0.05
        left, top = round(self.part[0] - WINDOW[0]), round(self.part[1] - WINDOW[1])
        shown = Image.fromarray(colors).crop((left, top, left + round(self.part[2]), top + round(self.part[3])))

        return shown.resize(size, Image.Resampling.BOX)

    def click(self, place: tuple[float, float]) -> bool:
        self.clicks.append(place)
        self.clock.now += 0.02

        return True

    def is_still(self) -> bool:
        return True

    def holds(self) -> bool:
        return True


@pytest.mark.parametrize("area", [WINDOW, PART], ids=["the window", "a part of it"])
@pytest.mark.parametrize("speed", [600, 800])
def test_what_moves_out_of_where_things_may_come_is_not_followed_there(area: tuple[float, ...], speed: float) -> None:
    world = Leaver(area[0] + area[2], speed)
    surface = Surface(Eyes(world, 42, WINDOW, world.clock), world, WINDOW)
    example = WINDOW[0] + world.right_side() - SIDE / 2, WINDOW[1] + 300 + SIDE / 2

    Reacting(lambda: False, world.clock.pump).hit(
        Hand(world.click, lambda _: True), surface, Task(Order("", 12), example, area, (0, 0)))

    assert world.clicks and all(ground.inside(area, place) for place in world.clicks)


@pytest.mark.parametrize(("missed", "is_seen"), [(1, True), (2, True), (3, False)])
def test_a_first_look_that_failed_is_taken_again(missed: int, is_seen: bool) -> None:
    world = Leaver(WINDOW[0] + WINDOW[2], 0)
    captured, left = world.capture_part, iter(range(missed))
    world.capture_part = lambda *part: captured(*part) if next(left, None) is None else None
    surface = Surface(Eyes(world, 42, WINDOW, world.clock), world, WINDOW)
    example = WINDOW[0] + world.right_side() - SIDE / 2, WINDOW[1] + 300 + SIDE / 2

    ended = Reacting(lambda: False, world.clock.pump).hit(
        Hand(world.click, lambda _: True), surface, Task(Order("", 1), example, WINDOW, (0, 0)))

    assert bool(world.clicks) == is_seen and (ended.outcome is Outcome.UNSEEN) != is_seen
