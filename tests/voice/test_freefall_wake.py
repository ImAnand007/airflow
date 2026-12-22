import pytest

from runtime.activation import Activation, Settings
from runtime.wake import Wake


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("hey freefall open notes", "en", "open notes"),
        ("Hey, free fall, Open Notes.", "en", "Open Notes."),
        ("hey,free,fall,  Open Notes", "en", "Open Notes"),
        ("hola freefall abrí Safari", "es", "abrí Safari"),
        ("¡Oye,  free   fall, Abrí Último!", "es", "Abrí Último!"),
        ("hola,,  free, fall, Abrí Safari", "es", "Abrí Safari"),
    ],
)
def test_the_branded_wake_phrases_strip_and_keep_the_rest_unchanged(text, lang, expected):
    wake = Wake()

    assert wake.strip(text, lang) == expected


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("freefall open notes", "en"),
        ("free fall open notes", "en"),
        ("freefall abrí Safari", "es"),
        ("free fall abrí Safari", "es"),
    ],
)
def test_the_bare_product_name_never_wakes(text, lang):
    wake = Wake()

    assert wake.strip(text, lang) is None


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("hey. freefall open notes", "en"),
        ("please hey freefall open notes", "en"),
        ("hey freefalling open notes", "en"),
        ("hola. freefall abrí Safari", "es"),
        ("decime hola freefall abrí Safari", "es"),
        ("oye free falling abrí Safari", "es"),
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
        ("Hey, Free Fall!", "en"),
        ("¡Hola,  freefall!", "es"),
    ],
)
def test_a_branded_wake_phrase_alone_gives_an_empty_command(text, lang):
    wake = Wake()

    assert wake.strip(text, lang) == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hey Freefall, open Notes", "open Notes"),
        ("Hola Freefall, abrí Safari", "abrí Safari"),
        ("Che, Freefall, abrí Safari", "abrí Safari"),
        ("Hey Freefall", "Hey Freefall"),
        ("che abrí Safari", "che abrí Safari"),
        ("computer science videos", "computer science videos"),
        ("search free fall on YouTube", "search free fall on YouTube"),
    ],
)
def test_the_key_to_talk_does_not_need_the_greeting_said_before_the_request(text, expected):
    assert Activation(Settings(mode="hold")).text(text, "en") == expected


def test_always_listening_keeps_the_greeting_that_says_who_is_addressed():
    assert Activation(Settings(mode="always")).text("Hey Freefall, open Notes", "en") == "Hey Freefall, open Notes"


def test_calling_by_name_in_the_local_idiom_wakes_and_is_not_part_of_the_request():
    assert Wake().strip("Che Freefall, abrí Safari", "es") == "abrí Safari"
