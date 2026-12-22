import pytest

from runtime.activation import Activation, Settings
from runtime.wake import Wake


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("hey airflow open notes", "en", "open notes"),
        ("Hey, air flow, Open Notes.", "en", "Open Notes."),
        ("hey,air,flow,  Open Notes", "en", "Open Notes"),
        ("hola airflow abrí Safari", "es", "abrí Safari"),
        ("¡Oye,  air   flow, Abrí Último!", "es", "Abrí Último!"),
        ("hola,,  air, flow, Abrí Safari", "es", "Abrí Safari"),
        ("Hola y Flow, abrí Safari", "es", "abrí Safari"),
        ("Hola Irflow, abrí Safari", "es", "abrí Safari"),
        ("Oye ay Flow, abrí notas", "es", "abrí notas"),
    ],
)
def test_the_branded_wake_phrases_strip_and_keep_the_rest_unchanged(text, lang, expected):
    wake = Wake()

    assert wake.strip(text, lang) == expected


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("airflow open notes", "en"),
        ("air flow open notes", "en"),
        ("airflow abrí Safari", "es"),
        ("air flow abrí Safari", "es"),
    ],
)
def test_the_bare_product_name_never_wakes(text, lang):
    wake = Wake()

    assert wake.strip(text, lang) is None


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("hey. airflow open notes", "en"),
        ("please hey airflow open notes", "en"),
        ("hey airflowing open notes", "en"),
        ("hola. airflow abrí Safari", "es"),
        ("decime hola airflow abrí Safari", "es"),
        ("oye air flowing abrí Safari", "es"),
    ],
)
def test_the_branded_wake_phrase_never_matches_mid_sentence_or_across_a_sentence(text, lang):
    wake = Wake()

    assert wake.strip(text, lang) is None


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("hey che open notes", "en", "open notes"),
        ("computer open notes", "en", "open notes"),
        ("hola che abrí Safari", "es", "abrí Safari"),
        ("che compu abrí Safari", "es", "abrí Safari"),
    ],
)
def test_the_existing_wake_aliases_still_work(text, lang, expected):
    wake = Wake()

    assert wake.strip(text, lang) == expected


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Hey, Air Flow!", "en"),
        ("¡Hola,  airflow!", "es"),
    ],
)
def test_a_branded_wake_phrase_alone_gives_an_empty_command(text, lang):
    wake = Wake()

    assert wake.strip(text, lang) == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hey Airflow, open Notes", "open Notes"),
        ("Hola Airflow, abrí Safari", "abrí Safari"),
        ("Che, Airflow, abrí Safari", "abrí Safari"),
        ("Hey Airflow", "Hey Airflow"),
        ("che abrí Safari", "che abrí Safari"),
        ("computer science videos", "computer science videos"),
        ("search air flow on YouTube", "search air flow on YouTube"),
    ],
)
def test_the_key_to_talk_does_not_need_the_greeting_said_before_the_request(text, expected):
    assert Activation(Settings(mode="hold")).text(text, "en") == expected


def test_always_listening_keeps_the_greeting_that_says_who_is_addressed():
    assert Activation(Settings(mode="always")).text("Hey Airflow, open Notes", "en") == "Hey Airflow, open Notes"


def test_calling_by_name_in_the_local_idiom_wakes_and_is_not_part_of_the_request():
    assert Wake().strip("Che Airflow, abrí Safari", "es") == "abrí Safari"
