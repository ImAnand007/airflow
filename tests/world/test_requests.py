from __future__ import annotations

from dataclasses import replace

from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import World
from tests.world.episodes import FINDER, NOTES, PLAYER, episode, folder, step

MUTE = episode("mute the player now", step('press button "Mute"', PLAYER))


def texts(world: World, sentence: str, bundle: str) -> list[str] | None:
    lines = known(world, sentence, "en", bundle)
    return None if lines is None else [line.text for line in lines]


def test_the_same_words_said_in_two_apps_are_two_requests() -> None:
    world, (one,) = learn(World(), episode("show the sidebar", step('press button "Sidebar"')))
    world, (other,) = learn(world, episode("show the sidebar", step('press menu "Show Sidebar"', NOTES)))

    assert texts(world, "show the sidebar", FINDER[0]) == [one.name]
    assert texts(world, "show the sidebar", NOTES[0]) == [other.name]
    assert known(world, "show the sidebar", "en", PLAYER[0]) is None


def test_a_request_that_opens_its_app_takes_the_place_of_the_one_that_needed_it_in_front() -> None:
    world, _ = learn(World(), folder("Taxes"))

    world, _ = learn(world, episode("create a folder named Photos", step('open_app "Finder"'),
                                    *folder("Photos").steps))

    assert len(world.requests) == 1
    assert known(world, "create a folder named Work", "en", NOTES[0]) is not None


def test_a_way_that_failed_is_replaced_by_the_longer_one_that_worked() -> None:
    world, _ = learn(World(), MUTE)
    longer = episode(MUTE.request, step('press button "Sound"', PLAYER), step('press button "Silence"', PLAYER))

    world, (silence,) = learn(world, replace(longer, ran=known(world, MUTE.request, "en", PLAYER[0])))

    assert texts(world, MUTE.request, PLAYER[0]) == [silence.name]


def test_a_way_that_needed_more_steps_afterwards_is_replaced() -> None:
    world, (mute,) = learn(World(), MUTE)
    more = episode(MUTE.request, *MUTE.steps, step('press button "Apply"', PLAYER))
    more = replace(more, ran=known(world, MUTE.request, "en", PLAYER[0]))

    world, (apply,) = learn(world, more)

    assert texts(world, MUTE.request, PLAYER[0]) == [mute.name, apply.name]


def test_a_way_that_failed_is_forgotten_even_when_the_repair_makes_no_request() -> None:
    world, _ = learn(World(), folder("Taxes"))
    repair = episode("create a folder named Photos", step("key cmd+shift+n"), None, step('press button "New"'))
    repair = replace(repair, ran=known(world, repair.request, "en", FINDER[0]))

    world, _ = learn(world, repair)

    assert world.requests == ()


def test_a_way_that_worked_again_or_belongs_to_other_words_stays() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))
    again = replace(folder("Photos"), ran=known(world, "create a folder named Photos", "en", FINDER[0]))
    other = episode("tidy up my things", None, ran=(f'run "{skill.name}" "Photos"',))

    assert learn(world, again)[0].requests == (replace(world.requests[0], wins=2),)
    assert learn(world, other)[0].requests == world.requests
