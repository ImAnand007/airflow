from __future__ import annotations

import pytest

from tests.aiming.worlds import COLORS, MIDDLE, Hanging, Kind, aimer_for


def aimed_at_the_top(world: Hanging) -> tuple[object, object]:
    aimer, eyes = aimer_for(world)
    aimer.aim(eyes.pixel_of(MIDDLE), eyes.pixel_of((600.0, 260.0)))

    return aimer.sight(), eyes


@pytest.mark.parametrize("is_next_alike", [False, True])
def test_what_went_is_seen_within_a_moment_also_when_the_next_one_has_its_color(is_next_alike: bool) -> None:
    world = Hanging(Kind(), 21)
    world.held, world.next = COLORS[1], COLORS[1] if is_next_alike else COLORS[4]
    sight, eyes = aimed_at_the_top(world)
    world.press("up")
    world.clock.now += 0.1

    assert any(sight.has_gone_in(eyes.look()) for _ in range(5))


def test_a_key_that_does_nothing_and_a_message_over_the_drawing_are_not_taken_for_it() -> None:
    world = Hanging(Kind(goes_after=60.0, has_message=True), 22)
    sight, eyes = aimed_at_the_top(world)
    world.press("space" if "space" not in world.kind.trigger else "down")
    world.clock.now = world.held_since + 45.0

    assert not any(sight.has_gone_in(eyes.look()) for _ in range(12))
