from __future__ import annotations

import numpy
import pytest

from runtime.placing.grid import grids_in
from runtime.placing.reader import Reader
from runtime.placing.schema import Scene
from runtime.steering.eyes import Eyes
from runtime.steering.schema import Look
from tests.placing.worlds import FRAME, Kind, Stack
from tests.steering.worlds import Crawler, Screen
from tests.steering.worlds import Kind as Crawling

KINDS = {
    "with-lines-between-cells": Kind(),
    "with-no-lines": Kind(has_lines=False, has_ghost=False),
    "fourteen-columns": Kind(columns=14, cell=24),
    "small-cells": Kind(cell=20),
    "on-an-empty-floor": Kind(filled_rows=0, has_lines=False),
    "with-a-margin": Kind(margin=10),
    "drawn-between-rows": Kind(is_smooth=True),
}


def first_scene(world: Stack | Crawler, looks: int = 40) -> tuple[Reader, Scene | None]:
    reader, eyes = Reader(), Eyes(Screen(world), 42, FRAME, world.clock)
    for _ in range(looks):
        scene = reader.find(eyes.look(), eyes.box_of(FRAME))
        if scene is not None:
            return reader, scene
        world.clock.pump(0.03)

    return reader, None


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_grid_the_pile_and_what_comes_down_are_read_off_the_drawing(kind: Kind, seed: int) -> None:
    world = Stack(kind, seed)

    reader, scene = first_scene(world)

    assert scene is not None and (reader.grid.columns, reader.grid.rows) == (kind.columns, kind.rows)
    assert reader.grid.cell * 2 == pytest.approx(kind.cell, abs=0.3)
    assert (scene.piece.shape, scene.piece.column) == (world.shape, world.column)
    assert numpy.array_equal(scene.pile, world.pile)


def test_something_that_crawls_is_not_read_as_something_that_comes_down() -> None:
    world = Crawler(Crawling(has_blocks=False), 4)

    reader, scene = first_scene(world, looks=20)

    assert scene is None and not reader.is_known


def test_the_shadow_on_the_pile_is_not_taken_for_a_part_of_it_right_under_the_thing_itself() -> None:
    world = Stack(Kind(rows_a_second=8.0), 2)
    reader, _ = first_scene(world)
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)
    came, seen = world.came, []
    while world.came == came:
        look = eyes.look()
        if world.came == came:
            seen.append(numpy.array_equal(reader.read(look).pile, world.pile))

    assert len(seen) > 10 and all(seen)


def test_a_window_that_shows_another_scene_is_not_searched_for_a_grid() -> None:
    world = Stack(Kind(), 1)
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)
    before = eyes.look()
    world.clock.pump(0.3)
    now = eyes.look()
    another = Look(before.at, 255 - before.colors)

    assert grids_in([before, now], eyes.box_of(FRAME))
    assert grids_in([another, now], eyes.box_of(FRAME)) == []


def test_a_part_of_the_window_with_nothing_in_it_has_no_grid() -> None:
    world = Stack(Kind(), 1)
    look = Eyes(Screen(world), 42, FRAME, world.clock).look()

    assert grids_in([look, look], (0.0, 0.0, 0.0, 0.0)) == []
