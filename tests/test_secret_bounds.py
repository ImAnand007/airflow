from __future__ import annotations

import pytest

from runtime import me


def test_a_masked_forward_separator_value_is_not_reread_as_a_reverse_secret() -> None:
    assert me.mask_secrets("alpha is my password: hunter2", "en") == (
        "alpha is my password: {secret.1}",
        ["hunter2"],
    )


def test_explicit_forward_markers_do_not_fall_back_to_reverse_on_a_placeholder() -> None:
    assert me.mask_secrets("alpha is my password: {secret.1}", "en") == (
        "alpha is my password: {secret.1}",
        [],
    )
    assert me.mask_secrets("alpha is my password is {secret.1}", "en") == (
        "alpha is my password is {secret.1}",
        [],
    )


def test_two_reverse_announcements_do_not_backtrack_into_each_other() -> None:
    assert me.mask_secrets("alpha is my password beta is my pin", "en") == (
        "{secret.1} is my password {secret.2} is my pin",
        ["alpha", "beta"],
    )


def test_an_overlapping_reverse_quote_does_not_duplicate_its_placeholder() -> None:
    assert me.mask_secrets('my password is "hunter2" is my pin', "en") == (
        "my password is {secret.1} is my pin",
        ["hunter2"],
    )


def test_a_joiner_only_explicit_value_is_masked() -> None:
    assert me.mask_secrets("password is the", "en") == ("password is {secret.1}", ["the"])


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("alpha is my password: hunter2", "en"),
        ("alpha is my password beta is my pin", "en"),
        ('my password is "hunter2" is my pin', "en"),
        ("password is the", "en"),
        ("la contraseña es la", "es"),
    ],
)
def test_masking_bounds_cases_twice_keeps_placeholders_and_returns_no_secrets(
    text: str, lang: str
) -> None:
    masked, secrets = me.mask_secrets(text, lang)

    assert secrets
    assert me.mask_secrets(masked, lang) == (masked, [])
