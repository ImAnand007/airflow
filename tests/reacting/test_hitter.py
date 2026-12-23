from __future__ import annotations

from dataclasses import replace

import numpy
import pytest

from runtime.reacting.enums import Outcome
from runtime.reacting.hitter import Hitter
from runtime.reacting.likeness import likeness_at
from runtime.reacting.schema import Senses
from runtime.steering.schema import Look
from tests.moving.fakes import Clock
from tests.reacting.worlds import FRAME, Gallery, Kind, hit_in, senses_of

TIMES = 12


@pytest.mark.parametrize(("kind", "slowest"), [
    (Kind(looks=(0.028, 0.032)), 0.045), (Kind(looks=(0.058, 0.062)), 0.075), (Kind(is_ring=True), 0.065),
    (Kind(size=20), 0.065), (Kind(distractors=8), 0.065), (Kind(is_shaded=True), 0.065),
    (Kind(fades_in=0.2, fades_out=0.2), 0.2), (Kind(grows_in=0.4), 0.21), (Kind(speed=150), 0.075),
    (Kind(speed=400), 0.13), (Kind(every=0.3, lives=0.6), 0.075), (Kind(answers_after=0.15), 0.075),
    (Kind(under_the_pointer=True), 0.075), (Kind(rings=5), 0.065), (Kind(rings=3, size=80), 0.065),
], ids=["quick looks", "slow looks", "ring", "small", "others around", "shaded", "fades", "grows", "slow", "fast",
        "crowd", "late answers", "under the pointer", "rings by turns", "large rings by turns"])
def test_each_one_is_hit_soon_after_it_shows_and_nothing_else_is(kind: Kind, slowest: float) -> None:
    world = Gallery(kind, 7)

    ended = hit_in(world, TIMES)

    assert ended.outcome is Outcome.DONE and ended.clicked == TIMES
    assert (world.wrong, world.expired) == (0, 0) and world.hits >= TIMES
    assert sorted(world.delays[1:])[len(world.delays) // 2] <= slowest


def test_the_time_that_is_told_is_not_shorter_than_the_real_one() -> None:
    world = Gallery(Kind(), 3)

    ended = hit_in(world, TIMES)

    real = sorted(world.delays[1:])[len(world.delays) // 2]
    assert real - 0.005 <= ended.usual_delay_in_seconds <= real + 0.025


def test_what_stays_after_a_click_is_never_clicked_again_and_ends_it() -> None:
    world = Gallery(Kind(stays=True, every=0.3), 2)

    ended = hit_in(world, TIMES)

    assert ended.outcome is Outcome.DEAF and world.wrong == 0
    assert world.hits == len(world.clicks) <= 4


def test_one_that_comes_where_another_just_went_is_told_as_one_more() -> None:
    world = Gallery(Kind(under_the_pointer=True), 7)

    ended = hit_in(world, 30)

    assert (world.hits, ended.gone) == (30, 30)


def test_what_stays_among_others_that_go_is_clicked_twice_at_most_and_never_told_as_gone() -> None:
    world = Gallery(Kind(still_ones=3), 0)

    ended = hit_in(world, 30)

    assert world.wrong <= 2 * world.kind.still_ones and ended.clicked == 30
    assert world.hits - 1 <= ended.gone <= world.hits


def test_it_ends_when_nothing_new_comes() -> None:
    world = Gallery(Kind(every=1000.0), 2)

    ended = hit_in(world, TIMES)

    assert (ended.outcome, ended.clicked, ended.gone) == (Outcome.QUIET, 1, 1)


class Dodger:
    """One thing that goes to the right and turns round while its second look is read."""

    def __init__(self) -> None:
        self.clock, self.looked_at, self.is_hit, self.clicks = Clock(), [], False, []

    def left(self) -> float:
        now = self.clock.now
        until = self.looked_at[1] if len(self.looked_at) > 1 else now

        return 100 + 200 * (until - 100.0) - 140 * (now - until)

    def look(self) -> Look:
        self.looked_at.append(self.clock.now)
        colors = numpy.full((200, 400, 3), 40, numpy.int16)
        if not self.is_hit:
            colors[80:104, round(self.left()):round(self.left()) + 24] = (250, 240, 230)
        self.clock.now += 0.05

        return Look(self.looked_at[-1], colors)

    def click(self, pixel: tuple[float, float]) -> bool:
        self.clicks.append(self.left() <= pixel[0] <= self.left() + 24)
        self.is_hit = self.is_hit or self.clicks[-1]

        return True


def test_one_that_turned_round_under_the_click_is_clicked_again() -> None:
    world = Dodger()
    senses = Senses(world.look, world.click, lambda _: True, world.clock, world.clock.pump, lambda: None)
    look = world.look()

    ended = Hitter(senses, likeness_at(look.colors, (world.left() + 12, 92)), 1).run(look)

    assert world.clicks == [False, True]
    assert (ended.clicked, ended.beside) == (1, 1)


def test_nothing_is_clicked_at_a_place_that_is_not_free() -> None:
    world = Gallery(Kind(every=1000.0), 5)
    senses, eyes = senses_of(world)
    look = senses.look()
    x, y = world.place_of(world.targets[0], look.at)
    likeness = likeness_at(look.colors, eyes.pixel_of((FRAME[0] + x, FRAME[1] + y)))

    ended = Hitter(replace(senses, may_click=lambda _: False), likeness, 3).run(look)

    assert world.clicks == [] and ended.outcome is Outcome.NOTHING


def test_a_point_a_little_beside_the_thing_still_names_it_and_one_on_the_ground_names_nothing() -> None:
    colors = numpy.full((300, 450, 3), 40, numpy.int16)
    colors[100:120, 200:220] = (250, 240, 230)

    assert likeness_at(colors, (232, 110)).size == (20.0, 20.0)
    assert likeness_at(colors, (320, 250)) is None
