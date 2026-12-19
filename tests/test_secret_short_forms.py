from __future__ import annotations

import pytest

from runtime import me


@pytest.mark.parametrize(
    ("text", "lang", "expected", "secret"),
    [
        ("password abc123", "en", "password {secret.1}", "abc123"),
        ("enter password hunter2", "en", "enter password {secret.1}", "hunter2"),
        ("pin 1234", "en", "pin {secret.1}", "1234"),
        ("passcode 4321", "en", "passcode {secret.1}", "4321"),
        ("clave abc123", "es", "clave {secret.1}", "abc123"),
        ("contraseña 1234", "es", "contraseña {secret.1}", "1234"),
        ("el pin 4321", "es", "el pin {secret.1}", "4321"),
        ("password hunter2", "en", "password {secret.1}", "hunter2"),
    ],
)
def test_bare_direct_values_are_masked(text: str, lang: str, expected: str, secret: str) -> None:
    assert me.mask_secrets(text, lang) == (expected, [secret])


def test_a_direct_word_value_is_masked():
    assert me.mask_secrets("password hunter", "en") == ("password {secret.1}", ["hunter"])


def test_an_explicit_value_that_is_a_verb_is_masked():
    assert me.mask_secrets("password is open", "en") == ("password is {secret.1}", ["open"])


def test_an_attached_separator_masks_the_whole_value():
    assert me.mask_secrets("password:hello world", "en") == (
        "password:{secret.1}",
        ["hello world"],
    )


def test_an_unknown_placeholder_after_an_announcement_is_masked_as_a_value():
    assert me.mask_secrets("password is {unexpected}", "en") == (
        "password is {secret.1}",
        ["{unexpected}"],
    )


def test_masked_direct_values_stay_idempotent():
    for lang, text in (
        ("en", "password abc123"),
        ("en", "password is open"),
        ("en", "password:hello world"),
        ("es", "el pin 4321"),
    ):
        masked, secrets = me.mask_secrets(text, lang)

        assert secrets
        assert me.mask_secrets(masked, lang) == (masked, [])


def test_true_placeholders_stay_unchanged():
    assert me.mask_secrets("password {secret.1}", "en") == ("password {secret.1}", [])
    assert me.mask_secrets("password:{secret.1}", "en") == ("password:{secret.1}", [])
    assert me.mask_secrets("password is {me.email}", "en") == (
        "password is {me.email}",
        [],
    )
    assert me.mask_secrets("my password is {me.email}", "en") == (
        "my password is {me.email}",
        [],
    )


def test_descriptive_words_after_a_term_are_not_treated_as_values():
    assert me.mask_secrets("change my password tomorrow", "en") == (
        "change my password tomorrow",
        [],
    )
    assert me.mask_secrets("open password settings", "en") == (
        "open password settings",
        [],
    )
    assert me.mask_secrets("cambiá mi contraseña mañana", "es") == (
        "cambiá mi contraseña mañana",
        [],
    )
