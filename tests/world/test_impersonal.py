from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world.impersonal import impersonal
from runtime.world.schema import App, Request, Skill, World

FINDER, TERMINAL, MESSAGES = "com.apple.finder", "com.apple.Terminal", "com.apple.MobileSMS"


def skill(*steps: str, **fields) -> Skill:
    made = Skill("create folder", FINDER, tuple(map(parse_line, steps)), ("name",), "makes a folder", wins=3, losses=1)
    return replace(made, **fields)


FOLDER = skill("key cmd+shift+n", 'type textfield "Name" "{name}"', expects=('row "{name}"',))


def request(ask: str = "create a folder named {name}", *lines: str, lang: str = "en") -> Request:
    return Request(ask, lang, tuple(map(parse_line, lines or ('run "create folder" "{name}"',))), wins=2)


def world(*skills: Skill, requests: tuple[Request, ...] = (), **app) -> World:
    return World({FINDER: App(FINDER, "Finder", **app)}, {one.name: one for one in skills}, requests)


def test_what_is_kept_has_no_record_yet() -> None:
    kept = impersonal(world(FOLDER, requests=(request(),)))

    assert kept.skills == {"create folder": replace(FOLDER, wins=0, losses=0)}
    assert kept.requests == (replace(request(), wins=0),)


@pytest.mark.parametrize("step", [
    'press row "Taxes 2026"', 'press link "Ana"', 'press button "taxes.pdf"', 'press tab "March 3, 2026"',
    'type "Dear Ana"', 'type "Dear {name}"', 'type textfield "Name" "Taxes"', 'open_path "~/Documents/Taxes"',
    'open_url "https://example.com/ana"', 'save "~/Documents/{name}"', 'select_text "Ana"', 'copy "Ana"',
    'answer "Ana"', 'note "Call Ana"', 'press button "ana@example.com"', 'press button "+54 11 5555 4444"',
    'press button "~/Taxes"', 'press button "/Users/ana/Taxes"', 'again "Ana" "{name}"',
])
def test_a_skill_with_something_of_a_person_in_a_step_is_left_out_with_its_requests(step: str) -> None:
    kept = impersonal(world(skill("key cmd+n", step), requests=(request(),)))

    assert kept == World()


@pytest.mark.parametrize("step", [
    'press button "New Folder"', 'press menu "File > Export"', 'press row "{name}"', 'type "{name}"', "key cmd+n",
    'open_path "{name}"', "scroll down", "tab new", "window left", 'open_app "Notes"', 'key enter on textfield "Name"',
])
def test_a_step_with_the_words_of_an_app_or_the_place_of_a_value_is_kept(step: str) -> None:
    assert list(impersonal(world(skill(step))).skills) == ["create folder"]


@pytest.mark.parametrize("fields", [
    {"name": "write to ana@example.com"}, {"does": "opens /Users/ana/Taxes"}, {"expects": ('row "Taxes"',)},
    {"expects": ('checkbox "Taxes 2026" on',)},
])
def test_a_skill_that_names_a_person_outside_its_steps_is_left_out(fields: dict[str, object]) -> None:
    assert impersonal(world(replace(FOLDER, **fields))) == World()


@pytest.mark.parametrize(("app", "step"), [
    (FINDER, 'press button "Delete"'), (FINDER, 'press button "Pay now"'), (FINDER, "key cmd+delete"),
    (FINDER, 'type textfield "Password" "{name}"'), (FINDER, 'confirm "{name}"'), (TERMINAL, 'type "{name}"'),
    (TERMINAL, "key enter"), (MESSAGES, "key enter"),
])
def test_a_skill_with_a_step_whose_words_show_a_risk_is_left_out(app: str, step: str) -> None:
    assert impersonal(world(skill(step, app=app))).skills == {}


@pytest.mark.parametrize("left_out", [
    request("create a folder in taxes", 'run "create folder" "Taxes"'),
    request("write to ana@example.com {name}"),
    request("open taxes.pdf and name it {name}"),
    request("create a folder named {name}", 'run "create folder" "/Users/ana/{name}"'),
    request("create a folder named {name}", 'run "another skill" "{name}"'),
    request(lang="xx"),
])
def test_a_request_with_something_of_a_person_or_with_an_unknown_skill_is_left_out(left_out: Request) -> None:
    kept = impersonal(world(FOLDER, requests=(left_out, request())))

    assert kept.requests == (replace(request(), wins=0),)


def test_a_value_with_a_place_in_it_only_repeats_words_of_the_request() -> None:
    trip = request("plan the trip to {name}", 'open_app "Finder"', 'run "create folder" "Trip to {name}"')

    assert impersonal(world(FOLDER, requests=(trip,))).requests == (replace(trip, wins=0),)


@pytest.mark.parametrize("added", ["https://example.com/?q={name}", "Report {name}", "{name} for Ana", "~/{name}"])
def test_a_value_with_words_the_request_does_not_say_is_left_out(added: str) -> None:
    adding = request("create a folder named {name}", f'run "create folder" "{added}"')

    assert impersonal(world(FOLDER, requests=(adding,))).requests == ()


def test_what_is_known_about_the_person_is_looked_for_everywhere() -> None:
    signing = skill('press button "Sign as Ana Gómez"', name="sign")
    said = world(FOLDER, signing, requests=(request("ana gomez, {name}"),),
                 effects={'press tab "Ana Gomez"': ('button "Edit"',), 'press tab "View"': ('button "Zoom"',)},
                 commands={"Window > Ana Gómez": "cmd+j", "File > New": "cmd+n"})

    kept = impersonal(said, ("Ana Gómez", ""))

    assert list(kept.skills) == ["create folder"] and kept.requests == ()
    assert kept.apps[FINDER] == App(FINDER, "Finder", {'press tab "View"': ('button "Zoom"',)}, {"File > New": "cmd+n"})


def test_a_map_keeps_the_controls_of_the_app_and_nothing_of_the_person() -> None:
    kept = impersonal(world(effects={"key cmd+n": ('textfield "Name"',), 'press row "Taxes"': ('button "Share"',),
                                     'press row "{row}"': ('button "Share"',), 'press tab "Files"': ('row "Taxes"',)},
                            commands={"File > Print taxes.pdf": "cmd+p", "File > New": "cmd+n"}))

    assert kept.apps[FINDER].effects == {"key cmd+n": ('textfield "Name"',), 'press row "{row}"': ('button "Share"',)}
    assert kept.apps[FINDER].commands == {"File > New": "cmd+n"}


def test_an_app_nothing_is_known_about_is_not_told() -> None:
    assert impersonal(world()) == World()
    assert list(impersonal(world(FOLDER)).apps) == [FINDER]
