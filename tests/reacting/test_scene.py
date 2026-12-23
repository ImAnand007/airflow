from __future__ import annotations

import numpy
import pytest
from PIL import Image

from runtime.reacting.enums import Outcome
from runtime.reacting.order import Order
from runtime.reacting.reacting import Hand, Reacting, Task
from runtime.reacting.scene import Scene
from runtime.reacting.schema import Ended
from runtime.steering.eyes import Eyes
from runtime.steering.schema import Look
from runtime.steering.steering import Surface
from tests.moving.fakes import Clock

WINDOW = (0.0, 0.0, 600.0, 400.0)
GAME, SHOP, COLOR = (43, 135, 209), (250, 250, 250), (240, 120, 20)
IN_THE_GAME, IN_THE_SHOP = [(100, 100), (300, 100), (500, 100)], [(100, 300), (250, 300), (400, 300), (520, 300)]
HALF = 20
SECONDS_UNTIL_THE_WATCH_TELLS = 0.5


class Pages:
    """A page with things to click, of which the third leads to a page with buttons that look like them."""

    def __init__(self, is_another_window: bool) -> None:
        self.clock, self.clicks, self.left_at = Clock(), [], None
        self.is_another_window = is_another_window

    def capture_part(self, number: int, part: tuple[float, ...]) -> Pages:
        self.pixels, self.image = self, None

        return self

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> Image.Image:
        self.clock.now += 0.04
        colors = numpy.full((round(WINDOW[3]), round(WINDOW[2]), 3), GAME if self.left_at is None else SHOP, numpy.uint8)
        shown = IN_THE_GAME[len(self.clicks):][:1] if self.left_at is None else IN_THE_SHOP
        for x, y in shown:
            colors[y - HALF:y + HALF, x - HALF:x + HALF] = COLOR

        return Image.fromarray(colors).resize(size, Image.Resampling.BOX)

    def click(self, place: tuple[float, float]) -> bool:
        self.clicks.append(place)
        self.clock.now += 0.02
        self.left_at = self.clock.now if len(self.clicks) == len(IN_THE_GAME) else self.left_at

        return True

    def is_still(self) -> bool:
        """As the watch of the turn last saw it, which is some moments ago."""
        return self.left_at is None or self.clock.now - self.left_at < SECONDS_UNTIL_THE_WATCH_TELLS or self.holds()

    def holds(self) -> bool:
        return self.left_at is None or not self.is_another_window


def hit_in(pages: Pages) -> Ended:
    surface = Surface(Eyes(pages, 42, WINDOW, pages.clock), pages, WINDOW)

    return Reacting(lambda: False, pages.clock.pump).hit(
        Hand(pages.click, lambda _: True), surface, Task(Order("", 6), IN_THE_GAME[0], WINDOW, (0, 0)))


def test_nothing_is_clicked_on_the_page_that_a_click_led_to() -> None:
    pages = Pages(is_another_window=True)

    ended = hit_in(pages)

    assert len(pages.clicks) == len(IN_THE_GAME) and ended.outcome is Outcome.LOST


@pytest.mark.parametrize("fault", [None, ValueError("the window is gone")])
def test_it_goes_on_in_a_page_that_draws_itself_anew_when_its_app_says_it_is_the_same(fault: Exception | None) -> None:
    pages = Pages(is_another_window=False)
    if fault is not None:
        pages.holds = lambda: (_ for _ in ()).throw(fault)

    ended = hit_in(pages)

    assert (ended.outcome is Outcome.DONE, len(pages.clicks)) == ((True, 6) if fault is None else (False, 3))


def test_a_page_that_never_rests_is_asked_about_once_for_each_click() -> None:
    clock, asked = Clock(), []
    looks = [Look(clock.now, numpy.full((20, 20, 3), 90 * (number % 2), numpy.int16)) for number in range(9)]
    scene = Scene(iter(looks).__next__, lambda: asked.append(len(asked)))

    for number in range(9):
        scene.look()
        if number in (2, 6):
            scene.clicked()

    assert len(asked) == 2 and scene.ended is None
