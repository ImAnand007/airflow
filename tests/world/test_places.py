from __future__ import annotations

import pytest

from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import Episode, World
from tests.world.episodes import FINDER, NOTES, episode, step


def test_a_row_the_task_went_through_stays_in_the_request_as_it_is() -> None:
    task = episode("turn on dark mode", step('press row "Appearance"', FINDER, 'button "Contrast"'),
                   step('press button "Dim"'))
    world, _ = learn(learn(World(), task)[0], task)

    (line,) = known(world, "turn on dark mode", "en", FINDER[0])
    assert line.arguments == ("Appearance",)


def test_a_task_that_copies_what_is_selected_behind_a_row_is_learned() -> None:
    task = episode("get me the serial number", step('press row "About"'), step("select all"), step("copy"))

    assert learn(World(), task)[0].requests[0].lines[0].arguments == ("About",)


def test_a_row_nobody_said_is_not_gone_to_until_the_same_words_led_there_twice() -> None:
    def track(order: str) -> Episode:
        return episode("track my package on the store", step(f'press row "{order}"', NOTES),
                       step('press button "Track"', NOTES))

    world, _ = learn(World(), track("Red shoes"))
    assert known(world, "track my package on the store", "en", NOTES[0]) is None

    world, _ = learn(world, track("Blue hat"))
    assert known(world, "track my package on the store", "en", NOTES[0]) is None
    assert len(world.requests) == 1


@pytest.mark.parametrize("steps", [
    ('press row "Taxes 2026.pdf"', 'press button "Print"'),                    # a file
    ('press row "Ana, your invoice of $40.50"', 'press button "Print"'),       # a message
    ('press row "ana@example.com"', 'press button "Print"'),
    ('press row "Shall we have lunch tomorrow"', 'press button "Print"'),
    ('press button "Print"', 'press row "Upstairs"'),                          # what was asked for, not the way to it
    ('type searchfield "Search" "x"', 'press row "Upstairs"', 'press button "Print"'),
])
def test_a_row_that_is_not_just_the_way_leaves_no_request(steps: tuple[str, ...]) -> None:
    world, created = learn(World(), episode("print my latest papers", *map(step, steps)))

    assert len(created) == 1
    assert world.requests == ()


def test_a_row_chosen_after_a_value_of_the_user_may_depend_on_it() -> None:
    world, _ = learn(World(), episode("call the plumber Ana now", step('press row "Ana"'), step('press row "Mobile"'),
                                      step('press button "Call"')))

    assert world.requests == ()


def test_a_row_chosen_after_a_search_is_a_result_and_not_a_place() -> None:
    world, _ = learn(World(), episode("print the taxes from my drive", step('type searchfield "Search" "taxes"'),
                                      step('press row "Upstairs"'), step('press button "Print"')))

    assert world.requests == ()


def test_a_shorter_way_that_was_never_confirmed_does_not_stand_in_the_way_of_another() -> None:
    general = step('press row "General"')
    long = episode("show the serial number", general, step('press button "About"'), step('press button "Details"'))
    short = episode("show the serial number", step('press row "System"'), step('press button "Report"'))
    world, _ = learn(World(), short)

    for _ in range(2):
        world, _ = learn(world, long)

    assert known(world, "show the serial number", "en", FINDER[0])[0].arguments == ("General",)


def test_a_request_across_apps_is_known_when_one_value_is_part_of_another() -> None:
    settings = ("com.example.settings", "Settings")
    trip = episode("armá el viaje a Lima: carpeta en Finder, nota en Notes y Settings en Sonido",
                   step("key cmd+shift+n"), step('type "Lima"'), step("key enter", FINDER, 'row "Lima"'),
                   step('open_app "Notes"', NOTES), step("key cmd+n", NOTES),
                   step('type "Viaje a Lima"', NOTES, 'cell "Viaje a Lima"'), step('open_app "Settings"', settings),
                   step('press row "Sonido"', settings, 'cell "Sonido"'), lang="es")

    world, _ = learn(World(), trip)
    found = known(world, "armá el viaje a Salta: carpeta en Finder, nota en Notes y Settings en Teclado", "es", FINDER[0])

    assert [line.arguments for line in found if line.verb == "run"] == [("Salta",), ("Viaje a Salta",), ("Teclado",)]


@pytest.mark.parametrize("said, is_known", [("TextEdit", True), ("Editor de Texto", True), ("Pages", False)])
def test_an_app_is_said_by_the_name_the_system_shows_or_by_its_own(said: str, is_known: bool) -> None:
    editor = ("com.apple.TextEdit", "Editor de Texto")
    task = episode(f"en {said} escribí Compras y guardá", step("key cmd+n", editor),
                   step('type "Compras"', editor), step('press button "Guardar"', editor, 'button "Listo"'), lang="es")

    assert bool(learn(World(), task)[0].requests) == is_known


@pytest.mark.parametrize("request_text, value, ask", [
    ("armá el viaje a Lima en Finder y Notes", "Viaje a Lima", "armá el viaje a {text} en Finder y Notes"),
    ("anotá pagar deuda de Ana en Finder y Notes", "pagar deuda de Ana", None),     # its words are private
    ("agregá un aviso de denunciar a Pedro en Finder y Notes", "Denunciar a Pedro", None),
    ("creá todo con el nombre viaje a Lima en Finder y Notes", "Viaje a Lima", None),
    ("armá el viaje a lima en Finder y Notes", "Viaje a lima", None),               # which word is the name?
    ("armá el informe anual de ventas de Lima en Finder y Notes", "Informe anual de ventas de Lima", None),
])
def test_only_the_name_in_a_phrase_of_the_sentence_is_a_value(request_text: str, value: str, ask: str | None) -> None:
    task = episode(request_text, step(f'type "{value}"'), step("key enter", FINDER, f'row "{value}"'),
                   step("key cmd+n", NOTES), step(f'type "{value}"', NOTES), lang="es")

    assert [request.ask for request in learn(World(), task)[0].requests] == ([ask] if ask else [])


def test_the_words_of_a_note_that_was_written_once_are_not_kept() -> None:
    task = episode("anotá la deuda de Pedro en Notes", step("key cmd+n", NOTES),
                   step('type "deuda de Pedro"', NOTES), lang="es")

    assert learn(World(), task)[0].requests == ()


def test_an_app_whose_identifier_ends_like_a_folder_does_not_stand_for_the_folder() -> None:
    drawing = ("com.example.Desktop", "Drawing")
    task = episode("export the cover to Desktop", step('press button "Export"', drawing, 'button "Save"'),
                   step('press button "Save"', drawing, 'button "Done"'))

    assert learn(World(), task)[0].requests == ()


def test_a_dictated_text_is_learned_without_its_words() -> None:
    task = episode("creá una nota que diga comprar pan mañana", step('open_app "Notes"', NOTES),
                   step("key cmd+n", NOTES, 'textarea "Body"'), step('type "comprar pan mañana"', NOTES), lang="es")
    learned = learn(World(), task)[0]

    assert [request.ask for request in learned.requests] == ["creá una nota que diga {text}"]
    assert "pan" not in str(learned)


def test_a_longer_value_nobody_said_leaves_no_request() -> None:
    trip = episode("make a folder named Lima and a note", step('type "Lima"'), step("key enter", FINDER, 'row "Lima"'),
                   step('open_app "Notes"', NOTES), step('type "Secret plan for Lima"', NOTES))

    assert learn(World(), trip)[0].requests == ()
