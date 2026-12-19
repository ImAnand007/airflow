from __future__ import annotations

import pytest

from runtime import me


@pytest.mark.parametrize(
    "text",
    [
        "dos números clave con sus unidades y dos conceptos clave. Al final, borrá solo notas.md",
        "conceptos clave en el segundo",
        "ordená por clave de ítem para el proyecto",
        "un concepto clave en el segundo",
        "un número clave en el segundo",
        "un punto clave en el segundo",
        "una palabra clave en el segundo",
        "una idea clave en el segundo",
        "dos puntos clave en el segundo",
        "dos palabras clave en el segundo",
        "dos ideas clave en el segundo",
        "dos números clave con sus unidades",
        "dos conceptos clave en el documento",
    ],
)
def test_spanish_non_secret_clave_phrases_are_not_masked(text: str) -> None:
    assert me.mask_secrets(text, "es") == (text, [])


def test_spanish_predicative_clave_is_not_masked() -> None:
    text = "El orden es clave porque explica el resultado"

    assert me.mask_secrets(text, "es") == (text, [])


@pytest.mark.parametrize(
    "text",
    [
        "pin this tab",
        "pin the tab",
        "pin a chat",
        "pin an email",
        "pin it",
        "token of appreciation",
        "a token gesture",
        "token effort",
    ],
)
def test_english_non_secret_pin_and_token_phrases_are_not_masked(text: str) -> None:
    assert me.mask_secrets(text, "en") == (text, [])


@pytest.mark.parametrize(
    ("text", "lang", "expected", "secret"),
    [
        ("clave es Baliroche", "es", "clave es {secret.1}", "Baliroche"),
        ("clave 1234", "es", "clave {secret.1}", "1234"),
        ("mi clave es tucan42", "es", "mi clave es {secret.1}", "tucan42"),
        ("la clave de acceso es tucan42", "es", "la clave de acceso es {secret.1}", "tucan42"),
        ("mi palabra clave es tucan42", "es", "mi palabra clave es {secret.1}", "tucan42"),
        ("pin 1234", "en", "pin {secret.1}", "1234"),
        ("my pin is 4321", "en", "my pin is {secret.1}", "4321"),
        ("my token is abc123", "en", "my token is {secret.1}", "abc123"),
    ],
)
def test_explicit_values_are_still_masked(
    text: str, lang: str, expected: str, secret: str
) -> None:
    assert me.mask_secrets(text, lang) == (expected, [secret])


def test_an_explicit_separator_after_an_adjective_phrase_is_still_masked() -> None:
    assert me.mask_secrets("mi palabra clave: tucan42", "es") == (
        "mi palabra clave: {secret.1}",
        ["tucan42"],
    )


def test_a_credential_after_a_non_secret_clave_phrase_is_masked() -> None:
    assert me.mask_secrets("dos conceptos clave y mi contraseña es hunter2", "es") == (
        "dos conceptos clave y mi contraseña es {secret.1}",
        ["hunter2"],
    )
