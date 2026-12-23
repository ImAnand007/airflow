from __future__ import annotations

import random
from dataclasses import replace

import pytest

from runtime.aiming.enums import Outcome
from runtime.steering.enums import Outcome as Halt
from tests.aiming.worlds import MIDDLE, Hanging, Kind, Launcher, aimer_for

KINDS = {
    "over-a-picture": Kind(),
    "over-one-color": Kind(is_textured=False),
    "short": Kind(reach=65),
    "long": Kind(reach=140),
    "turns-little": Kind(degrees_a_key=1.5, uneven=0.2),
    "turns-much": Kind(degrees_a_key=6),
    "slow-keys": Kind(key_lag=0.12),
    "turns-the-other-way": Kind(turns_other_way=True),
}
LARGEST_ERROR_IN_DEGREES = 5.0


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_it_ends_pointing_where_it_was_asked_and_says_how_far_off_it_is(kind: Kind) -> None:
    world, chance = Launcher(kind, 3), random.Random(3)
    aimer, eyes = aimer_for(world)
    middle = eyes.pixel_of((MIDDLE[0] + 7, MIDDLE[1] - 6))
    for _ in range(5):
        x, y = chance.uniform(330, 990), chance.uniform(180, 520)

        aimed = aimer.aim(middle, eyes.pixel_of((x, y)))

        off = world.heading - world.heading_to(x, y)
        assert aimed.outcome is Outcome.AIMED and abs(off) <= LARGEST_ERROR_IN_DEGREES
        assert abs(aimed.off - off) <= 2.5


def test_the_first_aim_learns_on_its_way_and_the_next_one_to_a_point_near_it_takes_under_a_second() -> None:
    world = Launcher(Kind(), 1)
    aimer, eyes = aimer_for(world)
    took = []
    for x in (420.0, 520.0):
        began = world.clock.now
        aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((x, 300.0)))
        took.append(world.clock.now - began)

    assert took[0] < 2.5 and took[1] < 1.0


@pytest.mark.parametrize("aside", [-50, -250, 45])
def test_a_middle_named_beside_what_turns_is_found_by_what_changes(aside: int) -> None:
    world = Hanging(Kind(), 2)
    aimer, eyes = aimer_for(world)

    aimed = aimer.aim(eyes.pixel_of((MIDDLE[0], MIDDLE[1] + aside)), eyes.pixel_of((560.0, 300.0)))

    assert aimed.outcome is Outcome.AIMED and abs(world.heading - world.heading_to(560.0, 300.0)) <= LARGEST_ERROR_IN_DEGREES


def test_something_that_changes_as_far_from_the_middle_as_the_tip_does_not_mislead_it() -> None:
    world = Hanging(Kind(), 14)
    aimer, eyes = aimer_for(world)
    offs = []
    for x in (560.0, 700.0, 620.0, 760.0, 590.0):
        aimed = aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((x, 250.0)))
        offs.append((aimed.outcome, abs(world.heading - world.heading_to(x, 250.0)) <= LARGEST_ERROR_IN_DEGREES))
        world.press("up")
        world.clock.now += 1.5
        world.capture()

    assert offs == [(Outcome.AIMED, True)] * 5


def test_what_turns_no_further_is_told_with_how_far_it_is_left() -> None:
    world = Launcher(Kind(furthest=45.0), 4)
    aimer, eyes = aimer_for(world)

    aimed = aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((MIDDLE[0] + 400, MIDDLE[1] - 40)))

    assert aimed.outcome is Outcome.SHORT and aimed.off < -30


def test_where_nothing_turns_it_says_so_after_both_keys() -> None:
    world = Launcher(Kind(key_lag=60.0, has_company=False), 5)
    aimer, eyes = aimer_for(world)

    aimed = aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((500.0, 300.0)))

    assert aimed.outcome is Outcome.NOTHING and set(world.sent) == {"left", "right"} and len(world.sent) <= 30


def test_a_stop_ends_it_before_the_next_key() -> None:
    world = Launcher(Kind(), 6)
    aimer, eyes = aimer_for(world, halted=lambda: Halt.STOPPED if world.sent else None)

    assert aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((500.0, 300.0))).outcome is Outcome.STOPPED
    assert len(world.sent) == 1


@pytest.mark.parametrize("goes_after", [0.4, 1.2, 3.0])
@pytest.mark.parametrize("degrees_a_key", [1.4, 4.0])
def test_it_is_learned_while_what_is_held_goes_by_itself_and_a_message_comes_over_it(goes_after: float, degrees_a_key: float) -> None:
    world = Hanging(Kind(goes_after=goes_after, has_message=True, degrees_a_key=degrees_a_key), 5)
    aimer, eyes = aimer_for(world)

    for x in (560.0, 740.0):
        aimed = aimer.aim(eyes.pixel_of((MIDDLE[0], MIDDLE[1] - 6)), eyes.pixel_of((x, 300.0)))

        assert aimed.outcome is Outcome.AIMED and abs(world.heading - world.heading_to(x, 300.0)) <= LARGEST_ERROR_IN_DEGREES


def test_a_drawing_that_takes_no_keys_is_clicked_once_and_then_aimed() -> None:
    world = Launcher(Kind(needs_a_click=True), 7)
    aimer, eyes = aimer_for(world)

    def click() -> bool:
        world.clicks += 1
        return True

    aimer.wake = click

    aimed = aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((560.0, 300.0)))

    assert aimed.outcome is Outcome.AIMED and world.clicks == 1


def test_what_was_learned_wrong_is_learned_again_in_the_same_line() -> None:
    world = Launcher(Kind(), 8)
    aimer, eyes = aimer_for(world)
    aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((560.0, 300.0)))
    aimer.dial = replace(aimer.dial, length=aimer.dial.length * 3)

    aimed = aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((740.0, 300.0)))

    assert aimed.outcome is Outcome.AIMED and abs(world.heading - world.heading_to(740.0, 300.0)) <= LARGEST_ERROR_IN_DEGREES


@pytest.mark.parametrize("middle", [(-60.0, 9000.0), (300.0, 9000.0)])
def test_a_point_out_of_the_window_turns_nothing(middle: tuple[float, float]) -> None:
    aimer, _ = aimer_for(Launcher(Kind(), 3))

    assert aimer.aim(middle, (300.0, 100.0)).outcome is Outcome.NOTHING
