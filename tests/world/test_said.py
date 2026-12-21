from __future__ import annotations

import pytest

from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.privacy import is_content
from runtime.world.said import said_values
from runtime.world.schema import World
from tests.world.episodes import FINDER, episode, lines, step


@pytest.mark.parametrize("kind", ["button", "tab", "checkbox", "menu", "radio"])
@pytest.mark.parametrize("sentence, other, lang", [
    ("open the chat with Ana", "open the chat with Bob", "en"),
    ("abrí el chat de Ana", "abrí el chat de Bob", "es")])
def test_a_control_the_user_called_by_its_name_is_a_value(kind: str, sentence: str, other: str, lang: str) -> None:
    world, (skill,) = learn(World(), episode(sentence, step(f'press {kind} "Ana"', FINDER, 'textarea "Message"'),
                                             lang=lang))

    assert lines(skill.steps) == [f'press {kind} "{{{kind}}}"']
    assert known(world, other, lang, FINDER[0])[0].arguments == ("Bob",)


@pytest.mark.parametrize("sentence, label, lang", [
    ("share the photo with everyone", "Share", "en"),          # the verb
    ("please share the photo with everyone", "Share", "en"),
    ("can you share the photo with everyone", "Share", "en"),
    ("rename the photo and save", "Save", "en"),
    ("make a new folder in Finder", "New Folder", "en"),        # what it is
    ("show the sidebar in Finder", "Sidebar", "en"),
    ("go to Text in the editor", "Text", "en"),
    ("show the sidebar", "Sidebar", "en"),
    ("turn on shuffle", "Shuffle", "en"),                       # nothing else says what is asked for
    ("turn on night mode", "Night mode", "en"),
    ("guardá la foto y compartila", "Guardá", "es"),
    ("mostrá la barra lateral en Finder", "Barra lateral", "es"),
])
def test_the_verb_and_the_noun_of_a_request_are_not_values(sentence: str, label: str, lang: str) -> None:
    task = episode(sentence, step(f'press button "{label}"'), lang=lang)

    world, (skill,) = learn(World(), task)

    assert said_values(task) == frozenset()
    assert lines(skill.steps) == [f'press button "{label}"']


def test_a_literal_control_still_makes_a_request_of_the_same_words() -> None:
    world, _ = learn(World(), episode("turn on night mode", step('press checkbox "Night mode"', state="on")))

    assert known(world, "turn on night mode", "en", FINDER[0]) is not None
    assert known(world, "turn on day mode", "en", FINDER[0]) is None


def test_an_option_behind_a_place_nobody_said_belongs_to_that_place() -> None:
    task = episode("turn on dark mode", step('press row "Appearance"', FINDER, 'radio "Dark"'),
                   step('press radio "Dark"', state="on"))
    world, _ = learn(learn(World(), task)[0], task)

    assert known(world, "turn on dark mode", "en", FINDER[0])[0].arguments == ("Appearance",)
    assert known(world, "turn on airplane mode", "en", FINDER[0]) is None


@pytest.mark.parametrize("sentence, lang", [("turn on the wifi in this Mac", "en"), ("prendé el wifi", "es")])
def test_a_switch_named_like_the_row_that_led_to_it_is_the_same_value(sentence: str, lang: str) -> None:
    task = episode(sentence, step('press row "Wi-Fi"', FINDER, 'switch "Wi-Fi"'),
                   step('press switch "Wi-Fi"', state="on"), lang=lang)

    _, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ['press row "{row}"', 'press switch "{row}"']
    assert skill.expects == ('switch "{row}" on',)


def test_a_place_and_the_switch_named_like_it_are_kept_in_the_request() -> None:
    task = episode("prendé el wifi", step('press row "Wi-Fi"'), step('press switch "Wi-Fi"', state="on"), lang="es")
    world, _ = learn(learn(World(), task)[0], task)

    assert known(world, "prendé el wifi", "es", FINDER[0])[0].arguments == ("Wi-Fi",)


@pytest.mark.parametrize("news, learned", [((), 1), (('button "Done"',), 2)])
def test_a_button_named_like_a_typed_text_is_a_value_only_when_the_text_brought_it_up(news: tuple[str, ...],
                                                                                      learned: int) -> None:
    task = episode("new tag called Done", step("key cmd+n"), step('type textfield "Name" "Done"', FINDER, *news),
                   step('press button "Done"'))

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps)[2:] == ['press button "{name}"'][:learned - 1]
    assert len(world.requests) == learned - 1


def test_the_label_of_a_field_is_never_a_value() -> None:
    world, (skill,) = learn(World(), episode("set the price in Title to Free",
                                             step('type textfield "Title" "Free"')))

    assert lines(skill.steps) == ['type textfield "Title" "{title}"']


def test_a_result_named_like_what_was_typed_but_for_its_case_is_the_same_value() -> None:
    world, (skill,) = learn(World(), episode("search for coldplay in the player",
                                             step('type searchfield "Search" "coldplay"', FINDER, 'row "Coldplay"'),
                                             step('open row "Coldplay"', FINDER, 'button "Play"')))

    assert lines(skill.steps) == ['type searchfield "Search" "{search}"', 'open row "{search}"']
    assert known(world, "search for adele in the player", "en", FINDER[0])[0].arguments == ("adele",)


def test_a_skill_that_takes_any_button_is_not_taken_for_one_that_presses_its_own() -> None:
    world, (chat,) = learn(World(), episode("open the chat with Ana", step('press button "Ana"')))

    world, (home,) = learn(world, episode("go back to the start page", step('press button "Overview"')))

    assert lines(home.steps) == ['press button "Overview"']
    assert world.skills[chat.name] == chat


@pytest.mark.parametrize("label", [
    "salaries-2025.xlsx", "Ana Gomez - offer.pdf", "notes.txt (edited)", "Balance $5,230.10", "€ 40", "100%",
    "12/05", "10:42", "2026-12-21", "Budget 2025", "March 5", "22 dic", "Lunes 3"])
def test_a_file_an_amount_or_a_date_is_content_in_any_language(label: str) -> None:
    assert is_content(label)


@pytest.mark.parametrize("label", ["Save", "Save as...", "Wi-Fi", "22", "Tuesday", "Heading 1", "May", "F5", "A/B", ""])
def test_the_name_of_a_control_is_not_content(label: str) -> None:
    assert not is_content(label)
