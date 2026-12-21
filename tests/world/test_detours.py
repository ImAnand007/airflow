from __future__ import annotations

import pytest

from runtime.world.detours import straightened
from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import Performed, World
from tests.world.episodes import FINDER, NOTES, PLAYER, episode, lines, step

NEW = step('press button "New folder"', FINDER, 'textfield "Name"', 'button "OK"')
OK = step('press button "OK"', FINDER, 'row "untitled"')


def typed(text: str) -> Performed:
    return step(f'type textfield "Name" "{text}"')


def kept(*steps: Performed) -> list[str]:
    return lines(taken.action for taken in straightened(steps))


def test_a_mistake_that_led_back_to_the_same_screen_is_left_out_and_teaches_no_request() -> None:
    world, (skill,) = learn(World(), episode("make a folder called Taxes in Finder", NEW, OK, NEW, typed("Taxes"), OK))

    assert lines(skill.steps) == ['press button "New folder"', 'type textfield "Name" "{name}"', 'press button "OK"']
    assert world.requests == ()


def test_a_text_that_was_typed_again_is_typed_once() -> None:
    cancel = step('press button "Cancel"')

    assert kept(NEW, typed("Taxes"), cancel, NEW, typed("Taxes"), OK) == kept(NEW, typed("Taxes"), OK)


def test_two_things_made_one_after_the_other_are_both_kept_and_asked_for_again() -> None:
    world, (skill,) = learn(World(), episode("make the folders Taxes and Photos in Finder",
                                             NEW, typed("Taxes"), OK, NEW, typed("Photos"), OK))

    assert skill.parameters == ("name", "name_2")
    assert len(skill.steps) == 6
    assert known(world, "make the folders Bills and Trips in Finder", "en", FINDER[0])[0].arguments == ("Bills", "Trips")
    assert known(world, "make the folders Bills, Trips and Plans in Finder", "en", FINDER[0]) is None


def test_the_same_text_committed_twice_teaches_no_request() -> None:
    world, _ = learn(World(), episode("make the folder Taxes in Finder", NEW, typed("Taxes"), OK, NEW, typed("Taxes"), OK,
                                      step('press button "Close"')))

    assert world.requests == ()


def test_what_was_done_over_with_the_same_text_teaches_no_skill() -> None:
    save, new = step("key cmd+s", NOTES), step("key cmd+n", NOTES, 'button "Bold"')
    body = step('type textarea "Body" "buy bread"', NOTES)

    _, created = learn(World(), episode("", body, save, new, body, step("key cmd+s", NOTES, 'button "Cancel"')))

    assert created == ()


def test_a_tab_opened_again_is_a_way_round_and_the_request_is_kept() -> None:
    general, advanced = (step(f'press tab "{name}"', PLAYER, f'button "{name} help"', state="on")
                         for name in ("General", "Advanced"))
    task = episode("clean the player cache", general, advanced, general, step('press button "Clean"', PLAYER))

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ['press tab "General"', 'press button "Clean"']
    assert known(world, "clean the player cache", "en", PLAYER[0]) is not None


def test_a_repeated_step_nothing_explains_teaches_nothing() -> None:
    twice = step('press button "Add"', NOTES), step('press button "Close"', NOTES), step('press button "Add"', NOTES)

    world, created = learn(World(), episode("add one more page to it", *twice))

    assert (created, world.requests) == ((), ())


def test_an_option_switched_twice_has_no_one_state_to_aim_for() -> None:
    on, off = (step('press checkbox "Bold"', NOTES, state=state) for state in ("on", "off"))

    _, created = learn(World(), episode("", on, step('type textarea "Body" "hi"', NOTES), off))

    assert created == ()


def test_a_button_that_led_to_another_page_each_time_belongs_to_the_skill() -> None:
    wizard = (step('press button "Next"', FINDER, 'button "Standard"'), step('press button "Standard"'),
              step('press button "Next"', FINDER, 'button "Finish"'))

    _, (skill,) = learn(World(), episode("set up the new printer", *wizard))

    assert len(skill.steps) == 3


@pytest.mark.parametrize("again", ['press button "Next"', "key tab"])
def test_going_through_pages_or_fields_is_not_a_repeated_commit(again: str) -> None:
    pages = step(again), step(again), step('press button "Print"')
    fields = step("key tab"), step('press button "Bold"'), step("key tab")

    assert learn(World(), episode("print the third invoice page", *pages))[0].requests == ()
    assert learn(World(), episode("print all invoice pages", *pages))[0].requests != ()
    assert kept(*fields) == ["key tab", 'press button "Bold"', "key tab"]


@pytest.mark.parametrize("useless, needed", [
    (step('press textfield "Name"'), typed("Taxes")),
    (step('focus textfield "Name"'), typed("Taxes")),
    (typed("Taxs"), typed("Taxes")),
    (step("scroll down"), OK),
    (step('press checkbox "Bold"', state="off"), step('press checkbox "Bold"', state="on")),
    (step('press row "Sound"'), step('press row "Sound"', FINDER, 'button "Balance"')),
])
def test_a_step_that_changed_nothing_is_left_out(useless: Performed, needed: Performed) -> None:
    assert kept(useless, needed) == kept(needed)


@pytest.mark.parametrize("first, second", [
    (step('type textarea "Body" "one"'), step('type textarea "Body" "two"')),      # a longer text goes on
    (step('press searchfield "Search"', FINDER, 'button "Filters"'), step('type searchfield "Search" "x"')),
    (step("scroll down", FINDER, 'button "More"'), step('press button "More"')),
    (step('press button "Bold"'), step("scroll down")),
    (step('press button "Louder"'), step('press button "Louder"')),
    (step('press column "Date"'), step('press column "Date"')),                    # sorts the other way
    (step('press row "Year"', FINDER, 'row "Month"'), step('press row "Year"')),
    (step('press row "Year"'), step('open row "Year"')),
])
def test_a_step_that_changed_something_is_kept(first: Performed, second: Performed) -> None:
    assert len(kept(first, second)) == 2


CACHE = step('press tab "Advanced"', PLAYER, 'button "Clear cache"', state="on")
CLEAR = step('press button "Clear cache"', PLAYER)
SONGS = step('press tab "Songs"', PLAYER, 'row "Yellow"', state="on")


def test_a_look_back_at_the_end_does_not_drop_the_work_before_it() -> None:
    general = step('press tab "General"', PLAYER, 'button "Help"', state="on")

    world, (skill,) = learn(World(), episode("clean the player cache", CACHE, CLEAR, general, CACHE))

    assert 'press button "Clear cache"' in lines(skill.steps)
    assert known(world, "clean the player cache", "en", PLAYER[0]) is not None


@pytest.mark.parametrize("sentence, steps", [
    ("clean the player cache", (CACHE, CLEAR, CACHE, step('press button "Close"', PLAYER))),
    ("play the song Yellow", (SONGS, step('open row "Yellow"', PLAYER), SONGS, step('press button "Louder"', PLAYER))),
])
def test_a_way_round_that_may_have_done_the_work_teaches_no_request(sentence: str,
                                                                    steps: tuple[Performed, ...]) -> None:
    assert learn(World(), episode(sentence, *steps))[0].requests == ()


def test_an_option_set_on_the_way_is_never_left_out() -> None:
    options = step('press button "Options"', FINDER, 'checkbox "Hidden files"')
    hidden = step('press checkbox "Hidden files"', state="on")

    assert len(kept(options, hidden, options, OK)) == 4
