from __future__ import annotations

from dataclasses import replace
from math import dist

import pytest

from runtime.aiming.discs import disc_at
from runtime.aiming.hanging import Field, Known, field_in, known_in
from runtime.aiming.pairs import after, pairs_in
from runtime.aiming.reading import Reading
from runtime.aiming.shots import shot_at, shots_in
from tests.aiming.worlds import COLORS, LEFT, MIDDLE, RADIUS, ROW, TOP, Hanging, Kind, Launcher, aimer_for

RED, BLUE, GREEN = COLORS[1], COLORS[4], COLORS[3]


def field_of(world: Hanging) -> Field:
    _, eyes = aimer_for(world)
    look = eyes.look()
    held = disc_at(look, eyes.pixel_of(MIDDLE))

    return field_in(look, held, known_in(look, held))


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

    assert len(field.discs) == len(world.hung) and field.loaded.radius * 2 == pytest.approx(RADIUS, abs=1)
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
    held = disc_at(look, eyes.pixel_of(MIDDLE))

    assert known_in(look, held) is None and field_in(look, held, Known(held.radius, held.radius)) is None


@pytest.mark.parametrize("down", [0, 2, 4])
@pytest.mark.parametrize("seed", [3, 12])
def test_figures_behind_and_bright_things_above_the_line_they_hang_from_are_no_such_things(seed: int, down: int) -> None:
    world = Hanging(Kind(has_figures=True), seed)
    world.down = down

    field = field_of(world)

    read = [(disc.middle[0] * 2, disc.middle[1] * 2) for disc in field.discs]
    drawn = [world.middle_of(cell) for cell in world.hung]
    assert len(read) == len(drawn) and all(min(dist(place, other) for other in read) <= 5 for place in drawn)
    assert field.top * 2 == pytest.approx(TOP + ROW * down, abs=6) and all(shot.lands[1] > field.top for shot in shots_in(field))


def test_a_message_over_the_drawing_does_not_become_the_line_they_hang_from() -> None:
    world = Hanging(Kind(has_figures=True, has_message=True, goes_after=8.0), 9)
    _, eyes = aimer_for(world)
    reading, held = Reading(eyes, world.clock.pump), disc_at(eyes.look(), eyes.pixel_of(MIDDLE))
    first = reading.at_rest(held, 0)
    world.clock.now = world.held_since + 5.7

    behind = reading.at_rest(held, len(first.discs))

    assert len(behind.discs) == len(first.discs) == len(world.hung) and behind.top == first.top


def test_what_was_let_go_is_waited_for_until_it_lies() -> None:
    world = Hanging(Kind(is_textured=False), 17)
    aimer, eyes = aimer_for(world)
    aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((560.0, 260.0)))
    reading, before = Reading(eyes, world.clock.pump), len(world.hung)
    reading.at_rest(aimer.middle, 0)
    world.press("up")
    world.clock.now += 0.15

    field = reading.at_rest(aimer.middle, 0)

    assert world.shots == 1 and len(field.discs) == len(world.hung) != before


def test_the_best_of_two_shots_sets_up_the_second_with_the_first() -> None:
    world = hanging(RED, c3r0=RED, c0r0=BLUE, c7r0=GREEN)
    world.next = RED

    first, second = pairs_in(field_of(world))[0]

    assert first.alike == 1 and second.alike == 2


def test_what_is_left_after_a_shot_has_neither_the_ones_that_went_nor_those_that_hung_from_them() -> None:
    world = hanging(RED, c3r0=RED, c4r0=RED, c3r1=BLUE, c0r0=BLUE, c7r0=GREEN)
    field = field_of(world)

    left = after(field, shots_in(field)[0])

    assert len(left.discs) == 2


def test_a_way_is_judged_by_what_hangs_there_now() -> None:
    world = hanging(RED, c3r0=RED, c4r0=RED, c0r0=BLUE)
    planned = shots_in(field_of(world))[0]
    world.held = GREEN

    assert planned.alike == 2 and shot_at(field_of(world), planned.aim).alike == 0


def test_what_would_stay_near_where_it_is_let_go_is_worth_less_than_a_place_with_none_of_its_color() -> None:
    shot = next(shot for shot in shots_in(field_of(hanging(RED, c3r0=RED, c0r0=BLUE, c7r0=GREEN))) if shot.alike == 1)

    assert replace(shot, room=4.0).worth < 0 < shot.worth


def test_two_shots_that_leave_less_to_do_come_first() -> None:
    world = hanging(RED, c1r0=RED, c2r0=RED, c6r0=BLUE, c7r0=BLUE)
    world.next = BLUE

    first, second = pairs_in(field_of(world))[0]

    assert (first.alike, second.alike) == (2, 2)


def test_with_none_of_its_color_it_goes_under_what_the_next_one_takes_down() -> None:
    world = hanging(GREEN, c3r0=RED, c4r0=RED, c0r0=BLUE)
    world.next = RED

    first, second = pairs_in(field_of(world))[0]

    assert (first.alike, second.alike, second.hanging) == (0, 2, 1)
