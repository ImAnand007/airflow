from __future__ import annotations

from dataclasses import replace

import pytest

from tests.world.test_match import ENGLISH, NEW_FOLDER, ask, lines

@pytest.mark.parametrize("transcript", [
    "crear una carpeta llamada Viajes", "¿Me podés crear una carpeta con el nombre Viajes, por favor?",
    "che, haceme una carpeta que se llame Viajes", "quiero que me crees una carpeta llamada Viajes gracias",
])
def test_the_same_request_in_other_words_is_known(transcript: str) -> None:
    assert lines(transcript, NEW_FOLDER) == ['run "create folder" "Viajes"']


@pytest.mark.parametrize("transcript", ["Can you make a folder called Trips, please?", "make me a folder with the name Trips"])
def test_the_same_request_in_other_english_words_is_known(transcript: str) -> None:
    assert lines(transcript, ENGLISH, lang="en") == ['run "create folder" "Trips"']


SAYING = ask("creá una nota que diga {body}", 'open_app "Notes"', 'run "write note" "Lista" "{body}"')


@pytest.mark.parametrize("transcript", [
    "creá una nota que diga llamar al plomero mañana", "haceme una nota con el texto llamar al plomero mañana, por favor",
])
def test_a_dictated_text_is_a_whole_value(transcript: str) -> None:
    said = replace(SAYING, wins=1)

    assert lines(transcript, said) == ['open_app "Notes"', 'run "write note" "Lista" "llamar al plomero mañana"']


@pytest.mark.parametrize("text", [
    "llamar al plomero y mandásela a Ana", "llamar al plomero, abrí Mail", "llamar al plomero después cerrá todo",
    "una " * 13, "ver example.com mañana",
])
def test_a_text_that_may_hold_another_instruction_is_planned(text: str) -> None:
    assert lines(f"creá una nota que diga {text}", replace(SAYING, wins=1)) is None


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
