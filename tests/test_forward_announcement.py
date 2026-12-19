from __future__ import annotations

import pytest

from runtime import me


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("my password : hunter2", "my password : {secret.1}"),
        ("my password = hunter2", "my password = {secret.1}"),
        ("password = correct horse battery", "password = {secret.1}"),
    ],
)
def test_a_spaced_separator_announces_the_following_value(text: str, expected: str) -> None:
    assert me.mask_secrets(text, "en")[0] == expected


def test_a_password_for_a_long_account_phrase_masks_the_value_after_it() -> None:
    assert me.mask_secrets("password for my very long work account is hunter2", "en") == (
        "password for my very long work account is {secret.1}",
        ["hunter2"],
    )


def test_a_verb_inside_an_account_descriptor_does_not_cancel_the_announcement() -> None:
    assert me.mask_secrets("password for my open work account is hunter2", "en") == (
        "password for my open work account is {secret.1}",
        ["hunter2"],
    )


def test_a_spaced_colon_after_an_account_descriptor_masks_the_value() -> None:
    assert me.mask_secrets("password for my work account : hunter2", "en") == (
        "password for my work account : {secret.1}",
        ["hunter2"],
    )


def test_a_comma_inside_a_multiword_secret_does_not_truncate_it() -> None:
    assert me.mask_secrets("my password is correct, horse battery staple", "en") == (
        "my password is {secret.1}",
        ["correct horse battery staple"],
    )


def test_a_disfluency_inside_a_multiword_secret_does_not_truncate_it() -> None:
    assert me.mask_secrets("my password is correct, uh, horse battery staple", "en") == (
        "my password is {secret.1}",
        ["correct horse battery staple"],
    )


def test_a_comma_followed_by_an_action_still_preserves_the_action_boundary() -> None:
    assert me.mask_secrets("my password is correct horse, open Safari", "en") == (
        "my password is {secret.1}, open Safari",
        ["correct horse"],
    )


def test_a_spaced_separator_announcement_stays_idempotent_after_masking() -> None:
    masked, secrets = me.mask_secrets("my password = hunter2", "en")

    assert secrets
    assert me.mask_secrets(masked, "en") == (masked, [])
