from __future__ import annotations

import pytest

from runtime.aiming.discs import disc_at
from runtime.aiming.shots import Field, field_in, shots_in
from tests.aiming.worlds import COLORS, LEFT, MIDDLE, RADIUS, Hanging, Kind, Launcher, aimer_for

RED, BLUE, GREEN = COLORS[1], COLORS[4], COLORS[3]


def field_of(world: Hanging) -> Field:
    _, eyes = aimer_for(world)
    look = eyes.look()

    return field_in(look, disc_at(look, eyes.pixel_of(MIDDLE)))


def hanging(held: tuple[int, int, int], **colors: tuple[int, int, int]) -> Hanging:
    """A window with these things in it, each named by its place and its row: `c3r0`."""
    world = Hanging(Kind(is_textured=False), 1)
    world.held = held
    world.hung = {(int(name[1:name.index("r")]), int(name[name.index("r") + 1:])): color for name, color in colors.items()}

    return world


@pytest.mark.parametrize("seed", range(4))
def test_what_hangs_is_read_off_the_drawing_with_the_walls_beside_it(seed: int) -> None:
    world = Hanging(Kind(is_textured=False), seed)

    field = field_of(world)

    assert len(field.discs) == len(world.hung) and field.loaded.radius * 2 == pytest.approx(RADIUS, abs=2)
    assert field.left * 2 == pytest.approx(LEFT, abs=6) and field.right * 2 == pytest.approx(LEFT + 16 * RADIUS, abs=6)


def test_a_straight_way_to_two_of_the_color_that_is_held_comes_first_with_what_hangs_from_them() -> None:
    world = hanging(RED, c3r0=RED, c4r0=RED, c3r1=BLUE, c0r0=BLUE, c7r0=GREEN)

    best = shots_in(field_of(world))[0]

    assert (best.alike, best.hanging, best.has_bounce) == (2, 1, False) and abs(best.lands[0] * 2 - MIDDLE[0]) < 80


def test_a_color_behind_others_is_reached_off_a_wall_whose_point_is_told() -> None:
    walled = {f"c{place}r{row}": BLUE for row in (2, 3) for place in range(1, 6)}
    world = hanging(RED, c0r0=RED, c1r0=RED, c2r0=BLUE, c3r0=BLUE, c4r0=BLUE, c2r1=BLUE, **walled)

    bounced = [shot for shot in shots_in(field_of(world)) if shot.has_bounce]

    assert all(shot.aim != shot.lands and (shot.aim[0] * 2 < LEFT + 3 * RADIUS or shot.aim[0] * 2 > LEFT + 13 * RADIUS)
               for shot in bounced)


def test_with_none_of_its_color_the_places_furthest_up_are_told() -> None:
    world = hanging(GREEN, c3r0=RED, c4r0=RED, c5r0=BLUE, c2r0=BLUE)

    shots = shots_in(field_of(world))

    assert shots and all(shot.alike == 0 and shot.lands[1] * 2 < 330 for shot in shots)


def test_a_window_with_nothing_round_ahead_has_no_ways_to_tell() -> None:
    world = Launcher(Kind(is_textured=False), 2)
    _, eyes = aimer_for(world)
    look = eyes.look()

    assert field_in(look, disc_at(look, eyes.pixel_of(MIDDLE))) is None
