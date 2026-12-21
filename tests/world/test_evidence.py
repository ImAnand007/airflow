from __future__ import annotations

from dataclasses import replace

from runtime.world.codec import decode, encode
from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import Episode, World
from tests.world.episodes import PLAYER, episode, folder, step


def test_a_state_a_control_was_left_in_is_expected_first() -> None:
    task = episode("", step('press checkbox "Shuffle"', PLAYER, 'button "Undo"', state="on"),
                   step('press button "Close"', PLAYER, 'button "Open"'))

    _, (skill,) = learn(World(), task)

    assert skill.expects == ('checkbox "Shuffle" on', 'button "Open"')


def test_turning_something_on_and_turning_it_off_are_two_skills() -> None:
    world, (on,) = learn(World(), episode("turn shuffle on", step('press checkbox "Shuffle"', PLAYER, state="on")))
    world, (off,) = learn(world, episode("now turn shuffle off", step('press checkbox "Shuffle"', PLAYER, state="off")))

    assert known(world, "turn shuffle on", "en", PLAYER[0])[0].text == on.name
    assert known(world, "now turn shuffle off", "en", PLAYER[0])[0].text == off.name
    assert on.expects[0].endswith(" on") and off.expects[0].endswith(" off")
    assert decode(encode(world)) == (world, True)


def test_the_same_press_is_another_skill_when_it_leaves_another_state() -> None:
    world, (on,) = learn(World(), episode("", step('press checkbox "Shuffle"', PLAYER, state="on")))

    world, (off,) = learn(world, episode("", step('press checkbox "Shuffle"', PLAYER, state="off")))

    assert world.skills[on.name] == on
    assert (on.expects, off.expects) == (('checkbox "Shuffle" on',), ('checkbox "Shuffle" off',))


def test_a_state_that_was_not_read_is_neither_another_skill_nor_forgotten() -> None:
    known_state = episode("", step('press checkbox "Shuffle"', PLAYER, state="on"))
    unread = episode("", step('press checkbox "Shuffle"', PLAYER))

    for first, second in ((known_state, unread), (unread, known_state)):
        world, _ = learn(learn(World(), first)[0], second)

        (skill,) = world.skills.values()
        assert skill.expects == ('checkbox "Shuffle" on',)


def test_a_skill_that_worked_again_no_longer_expects_what_did_not_come_up() -> None:
    def results(name: str, more: str) -> Episode:
        return episode("", step(f'type searchfield "Search" "{name}"', PLAYER, 'button "Filters"',
                                f'tab "{name}"', more))

    world, (skill,) = learn(World(), results("coldplay", 'button "More options for Yellow"'))
    world, _ = learn(world, results("adele", 'button "More options for Hello"'))

    assert skill.expects == ('button "Filters"', 'tab "{search}"', 'button "More options for Yellow"')
    assert world.skills[skill.name].expects == ('button "Filters"', 'tab "{search}"')


def test_a_run_that_left_the_opposite_state_does_not_change_what_the_skill_aims_for() -> None:
    world, (skill,) = learn(World(), episode("", step('press checkbox "Shuffle"', PLAYER, state="on")))
    left_off = step('press checkbox "Shuffle"', PLAYER, 'button "Retry"', state="off")

    world, _ = learn(world, episode("", left_off, ran=(f'run "{skill.name}"',)))

    assert world.skills[skill.name].expects == ('checkbox "Shuffle" on',)


def test_a_skill_that_was_run_is_refined_by_what_came_up_and_only_when_that_was_read() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))
    line = (f'run "{skill.name}" "Photos"',)
    *first, last = folder("Photos").steps

    unread, _ = learn(world, episode("", *first, replace(last, appeared=()), ran=line))
    again, _ = learn(world, episode("", *first, replace(last, appeared=())))
    refined, _ = learn(world, episode("", *first, replace(last, appeared=('row "Photos"',)), ran=line))

    assert unread.skills[skill.name].expects == again.skills[skill.name].expects == skill.expects
    assert refined.skills[skill.name].expects == ('row "{name}"',)
