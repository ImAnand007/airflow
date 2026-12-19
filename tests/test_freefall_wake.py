import pytest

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
