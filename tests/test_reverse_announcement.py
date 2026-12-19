from __future__ import annotations

import pytest

from runtime import me


@pytest.mark.parametrize(
    ("text", "lang", "expected", "secret"),
    [
        ("4821, es mi contraseña", "es", "{secret.1}, es mi contraseña", "4821"),
        ("xyz, is my password", "en", "{secret.1}, is my password", "xyz"),
    ],
)
def test_a_comma_after_a_reverse_value_stays_outside_the_placeholder(
    text: str, lang: str, expected: str, secret: str
) -> None:
    assert me.mask_secrets(text, lang) == (expected, [secret])


def test_a_reverse_english_password_with_a_conjunction_is_one_value():
    assert me.mask_secrets("correct horse and battery is my password", "en") == (
        "{secret.1} is my password",
        ["correct horse and battery"],
    )


def test_a_reverse_spanish_password_with_a_conjunction_is_one_value():
    assert me.mask_secrets("perro y gato es mi contraseña", "es") == (
        "{secret.1} es mi contraseña",
        ["perro y gato"],
    )


def test_a_reverse_password_with_an_interior_verb_is_one_value():
    assert me.mask_secrets("correct open horse is my password", "en") == (
        "{secret.1} is my password",
        ["correct open horse"],
    )


def test_a_reverse_password_starting_with_a_verb_is_one_value():
    assert me.mask_secrets("open sesame is my password", "en") == (
        "{secret.1} is my password",
        ["open sesame"],
    )


def test_a_reverse_announcement_does_not_take_a_previous_command():
    assert me.mask_secrets("open Safari and correct horse battery staple is my password", "en") == (
        "open Safari and {secret.1} is my password",
        ["correct horse battery staple"],
    )


def test_a_reverse_announcement_does_not_take_a_previous_spanish_command():
    assert me.mask_secrets("abrí Safari y perro gato es mi contraseña", "es") == (
        "abrí Safari y {secret.1} es mi contraseña",
        ["perro gato"],
    )


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("xyz is my new password", "en", "{secret.1} is my new password"),
        ("xyz es mi nueva clave", "es", "{secret.1} es mi nueva clave"),
        ("xyz is the wifi password", "en", "{secret.1} is the wifi password"),
    ],
)
def test_a_reverse_announcement_with_neutral_modifiers_masks_its_value(
    text: str, lang: str, expected: str
) -> None:
    assert me.mask_secrets(text, lang) == (expected, ["xyz"])


def test_an_adjective_before_a_reverse_announcement_is_not_a_secret():
    assert me.mask_secrets("this is my new password", "en") == (
        "this is my new password",
        [],
    )
    assert me.mask_secrets("esta es mi nueva clave", "es") == (
        "esta es mi nueva clave",
        [],
    )


def test_a_modified_password_forward_announcement_masks_only_its_value():
    masked, secrets = me.mask_secrets("my new password is hunter2", "en")

    assert masked == "my new password is {secret.1}"
    assert secrets == ["hunter2"]


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("4821, es mi contraseña", "es"),
        ("xyz, is my password", "en"),
        ("correct horse and battery is my password", "en"),
        ("perro y gato es mi contraseña", "es"),
        ("correct open horse is my password", "en"),
        ("xyz is my new password", "en"),
        ("xyz es mi nueva clave", "es"),
        ("xyz is the wifi password", "en"),
    ],
)
def test_reverse_announcement_masking_is_idempotent(text: str, lang: str) -> None:
    masked, secrets = me.mask_secrets(text, lang)

    assert secrets
    assert me.mask_secrets(masked, lang) == (masked, [])
