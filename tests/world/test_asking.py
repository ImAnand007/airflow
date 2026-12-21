from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world.fields import read_action
from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.name import Renamed, renamed
from runtime.world.schema import Skill, World
from tests.world.episodes import FINDER, NOTES, PLAYER, REMINDERS, episode, folder, lines, search, step


@pytest.mark.parametrize("request_text, value", [
    ("make a startup folder named art-deco", "art"),          # only part of another word
    ("make a folder named folder", "folder"),                 # said twice: which one is the name?
    ("make a tax folder", "Taxes 2026"),                      # composed by the planner
    ("make a folder named notes: work", "notes: work"),       # a pause inside the value
    ("make a folder named C", "C++"),
    ("make a folder named bread milk eggs", "bread milk eggs"),
    ("make a new folder in Finder please", "New Folder"),      # what it is, not what it is called
    ("make a folder in Finder please", "folder"),
])
def test_a_value_the_user_did_not_plainly_say_leaves_a_skill_without_a_request(request_text: str, value: str) -> None:
    world, created = learn(World(), folder(value, request_text))

    assert created[0].parameters == ("name",)
    assert world.requests == ()


@pytest.mark.parametrize("request_text", ["play jazz", "open jazz", "again jazz"])
def test_a_request_that_is_only_a_verb_and_a_value_is_not_stored(request_text: str) -> None:
    world, _ = learn(World(), episode(request_text, step('type searchfield "Search" "jazz"')))

    assert world.requests == ()


@pytest.mark.parametrize("line", ['open_url "https://github.com"', 'open_path "~/Downloads"'])
def test_an_address_or_a_path_does_not_make_a_request(line: str) -> None:
    value = parse_line(line).text

    world, created = learn(World(), episode(f"show me the place {value} in the window", step(line)))

    assert len(created[0].parameters) == 1
    assert world.requests == ()


def test_a_typed_number_only_takes_numbers() -> None:
    world, _ = learn(World(), episode("set the timer to 5 minutes", step('type textfield "Minutes" "5"')))

    assert world.requests[0].ask == "set the timer to {number} minutes"
    assert known(world, "set the timer to 12 minutes", "en", FINDER[0])[0].arguments == ("12",)
    assert known(world, "set the timer to five minutes", "en", FINDER[0]) is None


def test_a_file_name_only_takes_file_names() -> None:
    rename = episode("rename the file alpha.txt in the open folder to beta.txt", step('press cell "alpha.txt"'),
                     step("key enter"), step('type "beta.txt"'), step("key enter"))
    world, _ = learn(World(), rename)

    assert world.requests[0].ask == "rename the file {file} in the open folder to {file_2}"
    assert known(world, "rename the file plan.md in the open folder to Trip Plan.md", "en", FINDER[0])[0].arguments == (
        "plan.md", "Trip Plan.md")
    assert known(world, "rename the file plan in the open folder to notes", "en", FINDER[0]) is None


@pytest.mark.parametrize("parameter", ["file", "number"])
def test_a_plain_value_of_a_parameter_named_after_a_shape_makes_a_request(parameter: str) -> None:
    world, (skill,) = learn(World(), folder("Taxes"))
    named = renamed(world, (Renamed(skill.name, "create folder", (parameter,), "makes a folder"),))

    world, _ = learn(named, folder("Trips", "please add the folder Trips"))

    assert world.requests[-1].ask == "please add the folder {name}"


def test_a_number_after_an_article_is_still_a_value() -> None:
    world, _ = learn(World(), episode("start a 5 minute timer", step('type textfield "Minutes" "5"')))

    assert known(world, "start a 12 minute timer", "en", FINDER[0])[0].arguments == ("12",)


def test_accents_and_punctuation_do_not_hide_a_value_that_was_said() -> None:
    world, _ = learn(World(), folder("Reunión", "¡Creá una carpeta llamada «reunion»!", lang="es"))

    assert world.requests[0].ask == "Creá una carpeta llamada {name}"


def test_a_task_across_three_apps_is_three_skills_and_one_request_in_order() -> None:
    task = episode("make the folder Taxes, a note titled Plan and the reminder Call",
                   step('open_app "Finder"'), step('type textfield "Name" "Taxes"'),
                   step('open_app "Notes"', NOTES), step('type textfield "Title" "Plan"', NOTES),
                   step('open_app "Reminders"', REMINDERS), step('type textfield "Reminder" "Call"', REMINDERS))

    world, created = learn(World(), task)

    assert [skill.app for skill in created] == [FINDER[0], NOTES[0], REMINDERS[0]]
    assert world.requests[0].ask == "make the folder {name} a note titled {title} and the reminder {reminder}"
    opening, *runs = world.requests[0].lines
    assert opening.line() == 'open_app "com.apple.finder"'
    assert [line.text for line in runs] == [skill.name for skill in created]
    assert [line.arguments for line in runs] == [("{name}",), ("{title}",), ("{reminder}",)]


def test_an_app_that_is_only_opened_stays_in_the_request() -> None:
    world, created = learn(World(), episode("show my reminders app", step('open_app "Reminders"', REMINDERS)))

    assert created == ()
    assert lines(world.requests[0].lines) == ['open_app "Reminders"']


def test_what_worked_last_replaces_what_the_same_words_did_before() -> None:
    world, _ = learn(World(), folder("Taxes"))

    world, _ = learn(world, episode("create a folder named Photos", step('press button "New Folder"'),
                                    step('type textfield "Name" "Photos"')))

    assert len(world.skills) == 2
    assert [request.wins for request in world.requests] == [1]
    assert known(world, "create a folder named Work", "en", FINDER[0])[0].text == list(world.skills)[1]


def test_a_request_that_says_a_password_is_not_stored() -> None:
    world, _ = learn(World(), episode("open the bank page, my password is hunter2", step('press button "Bank"')))

    assert world.requests == ()


@pytest.mark.parametrize("day", ["22", "Tuesday"])
def test_a_date_the_planner_worked_out_does_not_make_a_request(day: str) -> None:
    world, created = learn(World(), episode("show my agenda for tomorrow", step(f'press button "{day}"')))

    assert len(created) == 1
    assert world.requests == ()


def test_a_request_in_an_unknown_language_is_not_stored() -> None:
    world, created = learn(World(), folder("Taxes", lang="xx"))

    assert len(created) == 1
    assert world.requests == ()


@pytest.mark.parametrize("request_text, lang", [
    ("create a folder named Taxes in Documents", "en"),
    ("create a folder named Taxes in documents", "en"),
    ("creá una carpeta llamada Taxes en documentos", "es"),
    ("create a folder named Taxes for Juan", "en"),
])
def test_a_place_or_a_name_that_no_step_used_does_not_make_a_request(request_text: str, lang: str) -> None:
    world, created = learn(World(), folder("Taxes", request_text, lang))

    assert len(created) == 1
    assert world.requests == ()


@pytest.mark.parametrize("request_text, line", [
    ("set the volume to 30", "key volumedown"), ("poné el volumen a 30", "key volumedown"),
    ("lower the brightness 3 times", 'press button "Darker"')])
def test_a_number_that_no_step_used_does_not_make_a_request(request_text: str, line: str) -> None:
    world, created = learn(World(), episode(request_text, step(line), step(line)))

    assert len(created) == 1
    assert world.requests == ()


def test_a_number_that_a_key_holds_makes_a_request() -> None:
    world, _ = learn(World(), episode("go to tab 3", step("key cmd+3")))

    assert known(world, "go to tab 3", "en", FINDER[0]) is not None


@pytest.mark.parametrize("request_text, lang", [
    ("click that button", "en"), ("close this window now", "en"), ("open the last tab", "en"),
    ("cerrá esta ventana", "es"), ("abrí la segunda pestaña", "es"),
    ("toggle the shuffle mode", "en"), ("show my latest invoices", "en"),
    ("alterná el modo aleatorio", "es"), ("mostrame los mensajes sin leer", "es"),
])
def test_a_request_that_points_at_the_screen_of_that_moment_is_not_stored(request_text: str, lang: str) -> None:
    world, created = learn(World(), episode(request_text, step('press button "Next"'), lang=lang))

    assert len(created) == 1
    assert world.requests == ()


def test_a_card_number_said_in_groups_is_not_stored() -> None:
    world, _ = learn(World(), episode("open the bank page for card 4111 1111 1111 1111", step('press button "Bank"')))

    assert world.requests == ()


def test_a_task_that_opened_its_app_is_known_from_any_app() -> None:
    world, _ = learn(World(), search("search for cats in the browser", "cats"))

    assert lines(known(world, "search for dogs in the browser", "en", NOTES[0]))[0].startswith("run ")


@pytest.mark.parametrize("sentence, is_known", [("show the sidebar", False), ("show the sidebar in Finder", True)])
def test_an_app_in_front_that_could_not_be_read_is_not_the_one_a_request_means(sentence: str, is_known: bool) -> None:
    world, _ = learn(World(), episode(sentence, step('press button "Sidebar"')))

    assert (known(world, sentence, "en", "") is not None) is is_known


def test_a_task_said_with_its_app_in_front_is_not_known_from_another_app() -> None:
    world, _ = learn(World(), episode("show the sidebar", step('press button "Sidebar"')))

    assert known(world, "show the sidebar", "en", FINDER[0]) is not None
    assert known(world, "show the sidebar", "en", NOTES[0]) is None


def test_a_request_that_names_its_app_is_known_from_any_app() -> None:
    world, _ = learn(World(), episode("show the sidebar in Finder", step('press button "Sidebar"')))

    assert known(world, "show the sidebar in Finder", "en", NOTES[0]) is not None


def test_saying_it_again_in_front_of_its_app_keeps_the_request_known_everywhere() -> None:
    task = episode("create a folder named Taxes", step('open_app "Finder"'), *folder("Taxes").steps)
    world, (skill,) = learn(World(), task)
    renamed = Skill("create folder", skill.app, tuple(parse_line(line.replace("{name}", "{folder}"))
                                                      for line in lines(skill.steps)), ("folder",), wins=1)
    opening = world.requests[0].lines[0]
    request = replace(world.requests[0], lines=(opening, read_action('run "create folder" "{name}"')))
    world = replace(world, skills={"create folder": renamed}, requests=(request,))

    world, _ = learn(world, folder("Photos"))

    assert world.requests == (replace(request, wins=2),)


def test_a_shorter_request_that_is_no_longer_trusted_is_replaced_by_a_longer_one() -> None:
    world, (short,) = learn(World(), episode("mute the player now", step('press button "Mute"', PLAYER)))
    world = replace(world, skills={short.name: replace(short, losses=2)})

    world, (longer,) = learn(world, episode("mute the player now", step('press button "Sound"', PLAYER),
                                            step('press button "Silence"', PLAYER)))

    assert [line.text for line in world.requests[0].lines] == [longer.name]


def test_a_request_with_a_part_that_is_no_longer_trusted_is_replaced() -> None:
    world, _ = learn(World(), folder("Taxes"))
    old = Skill("open view", FINDER[0], (parse_line("key cmd+1"),), wins=2, losses=2)
    request = replace(world.requests[0], lines=(read_action('run "open view"'), *world.requests[0].lines))
    world = replace(world, skills={**world.skills, old.name: old}, requests=(request,))

    world, _ = learn(world, folder("Photos"))

    assert len(world.requests[0].lines) == 1
    assert known(world, "create a folder named Work", "en", FINDER[0]) is not None


def test_only_an_opening_of_an_app_is_kept_from_a_longer_request() -> None:
    world, _ = learn(World(), folder("Taxes"))
    view = Skill("open view", FINDER[0], (parse_line("key cmd+1"),), wins=2)
    request = replace(world.requests[0], lines=(read_action('run "open view"'), *world.requests[0].lines))
    world = replace(world, skills={**world.skills, view.name: view}, requests=(request,))

    world, _ = learn(world, folder("Photos"))

    assert [line.text for line in world.requests[0].lines] == [next(iter(world.skills))]


def test_the_shorter_way_that_worked_wins_over_a_longer_one() -> None:
    world, (short,) = learn(World(), episode("mute the player now", step('press button "Mute"', PLAYER)))

    world, _ = learn(world, episode("mute the player now", step('press button "Sound"', PLAYER, 'button "Silence"'),
                                    step('press button "Silence"', PLAYER)))

    assert [line.text for line in world.requests[0].lines] == [short.name]


@pytest.mark.parametrize("lang, learned_from, asked, section", [
    ("es", "abrí Finder y andá a la sección de Sonido", "Abrí Finder y andá a la sección de pantalla.", "pantalla"),
    ("es", "abrí Finder y andá a la sección de Sonido", "abrí Finder y andá a la sección de Hora Local", "Hora Local"),
    ("en", "open Finder and go to the Sonido section", "Open Finder and go to the Displays section.", "Displays"),
])
def test_going_to_one_section_of_an_app_teaches_how_to_go_to_another(lang: str, learned_from: str, asked: str,
                                                                     section: str) -> None:
    row = 'press row "Sonido"'
    task = episode(learned_from, step('open_app "Finder"'), step(row), step(row, FINDER, 'button "Balance"'), lang=lang)

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ['press row "{row}"']
    assert [line.arguments for line in known(world, asked, lang, NOTES[0])] == [(section,)]
