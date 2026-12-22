from __future__ import annotations

import time
from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world.match import catalog, commands_note, effects_note, known, relevant
from runtime.world.schema import App, Request, Skill, World

FINDER, NOTES = "com.apple.finder", "com.apple.Notes"
FOLDER = Skill("create folder", FINDER, (parse_line('type textfield "Name" "{name}"'),), ("name",),
               "makes a folder in the open window", wins=3)
NOTE = Skill("write note", NOTES, (parse_line("key cmd+n"),), ("title", "body"), "writes a note")
BACK = Skill("go back", FINDER, (parse_line('press button "Back"'),))


def ask(sentence: str, *lines: str, lang: str = "es") -> Request:
    return Request(sentence, lang, tuple(parse_line(line) for line in lines))


NEW_FOLDER = ask("creá una carpeta llamada {name}", 'run "create folder" "{name}"')
NEW_NOTE = ask("creá una nota titulada {title} con texto {body}",
               'open_app "Notes"', 'run "write note" "{title}" "{body}"')
ENGLISH = ask("create a folder named {name}", 'run "create folder" "{name}"', lang="en")


def world(*requests: Request, skills: tuple[Skill, ...] = (FOLDER, NOTE, BACK)) -> World:
    return World({FINDER: App(FINDER, "Finder")}, {skill.name: skill for skill in skills}, requests)


def lines(transcript: str, *requests: Request, lang: str = "es", **stored) -> list[str] | None:
    found = known(world(*requests, **stored), transcript, lang, FINDER)
    return None if found is None else [line.line() for line in found]


@pytest.mark.parametrize("transcript, name", [
    ("Creá una carpeta llamada Impuestos.", "Impuestos"),
    ("crea una carpeta, llamada «Año Nuevo»", "Año Nuevo"),
    ("¡CREÁ UNA CARPETA LLAMADA gastos-2026!", "gastos-2026"),
])
def test_a_known_sentence_runs_with_the_spelling_of_the_user(transcript: str, name: str) -> None:
    assert lines(transcript, NEW_FOLDER) == [f'run "create folder" "{name}"']


@pytest.mark.parametrize("transcript", [
    "crear una carpeta llamada Viajes", "¿Me podés crear una carpeta con el nombre Viajes, por favor?",
    "che, haceme una carpeta que se llame Viajes", "quiero que me crees una carpeta llamada Viajes gracias",
])
def test_the_same_request_in_other_words_is_known(transcript: str) -> None:
    assert lines(transcript, NEW_FOLDER) == ['run "create folder" "Viajes"']


@pytest.mark.parametrize("transcript", ["Can you make a folder called Trips, please?", "make me a folder with the name Trips"])
def test_the_same_request_in_other_english_words_is_known(transcript: str) -> None:
    assert lines(transcript, ENGLISH, lang="en") == ['run "create folder" "Trips"']


@pytest.mark.parametrize("transcript", [
    "no crees una carpeta llamada Viajes", "no quiero que crees una carpeta llamada Viajes",
    "creaste una carpeta llamada Viajes", "creá dos carpetas llamadas Viajes", "borrá una carpeta llamada Viajes",
    "haceme una carpeta llamada Viajes y mandásela a Ana", "haceme una carpeta en Descargas llamada Viajes",
    "haceme una carpeta llamada Viajes mañana", "haceme una carpeta llamada por favor", "por favor",
])
def test_words_that_ask_for_something_else_are_not_the_same_request(transcript: str) -> None:
    assert lines(transcript, NEW_FOLDER) is None


def test_the_request_with_these_very_words_comes_first() -> None:
    other = ask("hacé una carpeta llamada {name}", 'run "go back"')

    assert lines("hacé una carpeta llamada Viajes", NEW_FOLDER, other) == ['run "go back"']
    assert lines("crear una carpeta llamada Viajes", NEW_FOLDER, other) is None


def test_a_name_that_is_one_of_the_listed_phrases_stays_as_it_was_said() -> None:
    assert lines("crear una carpeta llamada Hacer", NEW_FOLDER) == ['run "create folder" "Hacer"']


def test_a_courtesy_that_was_learned_does_not_have_to_be_said_again() -> None:
    polite = ask("por favor creá una carpeta llamada {name} gracias", 'run "create folder" "{name}"')

    assert lines("crear una carpeta llamada Viajes", polite) == ['run "create folder" "Viajes"']


def test_every_hole_takes_its_own_value() -> None:
    assert lines("creá una nota titulada Compras con texto leche", NEW_NOTE) == [
        'open_app "Notes"', 'run "write note" "Compras" "leche"']


@pytest.mark.parametrize("transcript", [
    "create a folder named Taxes and open it",
    "create a folder named Taxes then open Notes",
    "create a folder named Taxes in Documents",
    "create a folder named Taxes inside Documents",
    "create a folder named Taxes delete Photos too",
    "create a folder named Taxes, Photos",
    "create a folder named Taxes. Photos",
    "create a folder named Taxes tomorrow",
    "create a folder named Taxes again",
    "create a folder named taxes twice",
    "create a folder named Taxes quickly",
    "create a folder named Taxes Friday",
    "create a folder named .config",
    "create a folder named src/main",
    "create a folder named notes.txt",
    "create a folder named ana@example.com",
    "create a folder named this",
    "create a folder named it",
    "create a folder named {secret.1}",
    "create a folder named",
    "create a folder",
    "create a file named Taxes",
    "do not create a folder named Taxes",
    "",
])
def test_a_sentence_that_asks_for_more_or_for_something_else_is_not_known(transcript: str) -> None:
    assert lines(transcript, ENGLISH, lang="en") is None


@pytest.mark.parametrize("transcript", [
    "creá una carpeta llamada Impuestos y abrila", "creá una carpeta llamada Impuestos en Documentos",
    "creá una carpeta llamada Impuestos dentro de Documentos", "creá una carpeta llamada Impuestos mañana",
    "creá una carpeta llamada eso", "creá dos carpetas llamadas Impuestos",
])
def test_a_spanish_sentence_that_asks_for_more_is_not_known(transcript: str) -> None:
    assert lines(transcript, NEW_FOLDER) is None


def test_a_sentence_that_can_be_cut_in_two_places_is_not_known() -> None:
    assert lines("creá una nota titulada Pan con texto rico con texto leche", NEW_NOTE) is None


def test_two_holes_side_by_side_are_never_told_apart() -> None:
    side_by_side = ask("nueva nota {title} {body}", 'run "write note" "{title}" "{body}"')

    assert lines("nueva nota Compras leche", side_by_side) is None


def test_the_language_has_to_be_the_same() -> None:
    assert lines("create a folder named Taxes", ENGLISH, lang="es") is None


def test_a_request_that_is_the_start_of_another_does_not_take_its_sentence() -> None:
    inside = ask("creá una carpeta llamada {name} en Documentos", 'run "go back"', 'run "create folder" "{name}"')

    assert lines("creá una carpeta llamada Fotos en Documentos", NEW_FOLDER, inside) == [
        'run "go back"', 'run "create folder" "Fotos"']
    assert lines("creá una carpeta llamada Fotos", NEW_FOLDER, inside) == ['run "create folder" "Fotos"']


def test_a_sentence_with_two_readings_is_not_known() -> None:
    other = ask("creá una carpeta {kind} Fotos", 'run "create folder" "{kind}"')

    assert lines("creá una carpeta llamada Fotos", NEW_FOLDER, other) is None


def test_two_requests_that_do_the_same_are_one_reading() -> None:
    twin = ask("Creá una carpeta llamada {folder}", 'run "create folder" "{folder}"')

    assert lines("creá una carpeta llamada Fotos", NEW_FOLDER, twin) == ['run "create folder" "Fotos"']


@pytest.mark.parametrize("skills", [
    (), (Skill("create folder", FINDER, FOLDER.steps, ("name",), wins=1, losses=2),),
    (Skill("create folder", FINDER, FOLDER.steps, ("name", "color")),),
])
def test_a_request_whose_skill_is_missing_retired_or_changed_is_not_known(skills: tuple[Skill, ...]) -> None:
    assert lines("creá una carpeta llamada Fotos", NEW_FOLDER, skills=skills) is None


def test_relevant_skills_come_by_shared_words_then_app_then_record() -> None:
    stored = world(NEW_FOLDER, skills=(FOLDER, NOTE, replace(FOLDER, name="folder", app=NOTES, does="", wins=1)))

    assert [skill.name for skill in relevant(stored, "make a folder for photos", FINDER)] == ["create folder", "folder"]
    assert [skill.name for skill in relevant(stored, "open a folder", FINDER)] == ["create folder", "folder"]
    assert [skill.name for skill in relevant(stored, "one folder", NOTES)] == ["folder", "create folder"]
    assert relevant(stored, "quiero crear carpetas", FINDER, limit=1) == (FOLDER,)


@pytest.mark.parametrize("request_text", ["scroll to the last invoice", "read it in the window with me"])
def test_a_skill_of_the_app_in_front_needs_a_word_of_the_request(request_text: str) -> None:
    helper = replace(BACK, does="goes back with the first of the pages")

    assert relevant(world(skills=(helper,)), request_text, FINDER) == ()


def test_a_retired_skill_or_one_with_nothing_in_common_is_not_relevant() -> None:
    retired = Skill("create folder", FINDER, FOLDER.steps, ("name",), losses=2)

    assert relevant(world(skills=(retired, NOTE)), "create a folder", FINDER) == ()


def test_a_skill_that_only_types_where_the_keyboard_is_is_not_offered() -> None:
    typing = Skill("type text", NOTES, (parse_line('type "{text}"'),), ("text",), "types a text")

    assert relevant(world(skills=(typing, NOTE)), "write a text in a note", NOTES) == (NOTE,)


def test_the_catalog_has_one_line_per_skill() -> None:
    assert catalog((FOLDER, BACK), world().apps).splitlines() == [
        'run "create folder" "{name}"  makes a folder in the open window (Finder)',
        'run "go back"  press button "Back" (Finder)']


def test_text_from_the_file_cannot_start_a_line_of_its_own() -> None:
    hostile = Skill('a"\nb', "x\ny", BACK.steps, does="one\ndone")

    assert len(catalog((hostile,), {}).splitlines()) == 1


def test_the_effects_note_holds_the_lines_that_share_words_with_the_request_the_closest_first() -> None:
    app = App(FINDER, "Finder", {'press button "Share"': ('button "Copy link"', 'button "Mail"'),
                                 "key cmd+n": ('button "Old"',),
                                 'press button "New"': ('button "A"', 'button "B"', 'tab "C"', 'tab "D"',
                                                        'tab "Link"')})

    assert effects_note(app, "share a new link").splitlines() == [
        'press button "New" -> tab "Link", button "A", button "B", tab "C"',
        'press button "Share" -> button "Copy link", button "Mail"']
    assert effects_note(app, "press the button") == ""
    assert effects_note(App(FINDER, "Finder"), "share it") == ""


def test_the_effects_note_is_short_whatever_was_learned() -> None:
    app = App(FINDER, "Finder", {f'press button "Share {number}"': ('button "Go"',) for number in range(50)})

    shown = effects_note(app, "share this").splitlines()

    assert len(shown) == 8
    assert shown[0].startswith('press button "Share 49"')


def test_the_effects_note_says_first_how_to_get_to_a_tab_inside_another() -> None:
    app = App(FINDER, "Finder", {'press tab "Display"': ('tab "Colors"', 'button "A"', 'button "B"', 'button "C"',
                                                         'tab "Layout"'),
                                 'press tab "Layout"': ('button "Arrange"',)})

    assert effects_note(app, "arrange my screens").splitlines() == [
        'press tab "Display" -> tab "Layout", tab "Colors", button "A", button "B"',
        'press tab "Layout" -> button "Arrange"']


def menus(**commands: str) -> World:
    commands = commands or {"File > New Note": "cmd+n", "File > Close": "cmd+w"}
    finder = App(FINDER, "Finder", commands={"File > New": "x"})

    return World({NOTES: App(NOTES, "Notes", commands=commands), FINDER: finder})


def test_the_commands_of_an_app_the_request_names_are_known_before_it_is_in_front() -> None:
    assert commands_note(menus(), "write a new note in Notes", FINDER) == \
        'press menu "File > New Note" (cmd+n, Notes)'


@pytest.mark.parametrize(("request_text", "bundle"), [
    ("write a new note in Notes", NOTES),                # its read lists its menus already
    ("write a new note", FINDER),
    ("open the file in Notes", FINDER),                  # the name of a menu is not a command
])
def test_commands_are_left_out_of_a_request_that_does_not_need_them(request_text: str, bundle: str) -> None:
    assert commands_note(menus(), request_text, bundle) == ""


def test_the_commands_note_is_short_and_text_from_a_menu_cannot_start_a_line() -> None:
    commands = {f"File > New\ndone {number}": "cmd+n" for number in range(50)}

    assert len(commands_note(menus(**commands), "a new one in Notes", FINDER).splitlines()) == 4


def test_a_full_world_is_read_in_well_under_the_time_of_a_command() -> None:
    skills = tuple(Skill(f"create thing {number}", FINDER, FOLDER.steps, ("name",), "makes one more thing")
                   for number in range(200))
    requests = tuple(ask(f"creá una carpeta número {number} llamada {{name}} por favor",
                         f'run "create thing {number}" "{{name}}"') for number in range(200))
    stored, sentence = world(*requests, skills=skills), "creá una carpeta número 150 llamada Fotos por favor"
    assert known(stored, sentence, "es", FINDER) and relevant(stored, sentence, FINDER)

    started = time.perf_counter()
    for _ in range(20):
        known(stored, sentence, "es", FINDER)
        relevant(stored, sentence, FINDER)
    elapsed_in_milliseconds = (time.perf_counter() - started) / 20 * 1e3

    assert elapsed_in_milliseconds < 10          # about 1 ms on a laptop; the margin is for a busy machine
