from __future__ import annotations

import pytest

from runtime.me import mask_secrets

PLACED = [
    ("en", "type hunter2 in the password field", "type {secret.1} in the password field"),
    ("en", "type hunter2 in the password field and press enter",
     "type {secret.1} in the password field and press enter"),
    ("en", "put hunter2 in the password, please", "put {secret.1} in the password, please"),
    ("en", "in the password field type hunter2", "in the password field type {secret.1}"),
    ("en", "type hunter2 in the password field and in the confirm password field",
     "type {secret.1} in the password field and in the confirm password field"),
    ("en", "in the email field type a@b.com and in the password field type hunter2",
     "in the email field type a@b.com and in the password field type {secret.1}"),
    ("en", "type juan in the username field and hunter2 in the password field",
     "type juan in the username field and {secret.1} in the password field"),
    ("es", "escribí hunter2 en el campo de contraseña", "escribí {secret.1} en el campo de contraseña"),
    ("es", "poné hunter2 en la contraseña y apretá enter", "poné {secret.1} en la contraseña y apretá enter"),
    ("es", "en usuario poné juan y en contraseña poné hunter2",
     "en usuario poné juan y en contraseña poné {secret.1}"),
    ("es", "poné juan en usuario y hunter2 en contraseña", "poné juan en usuario y {secret.1} en contraseña"),
]


@pytest.mark.parametrize(("language", "said", "masked"), PLACED)
def test_a_password_said_with_its_field_is_hidden_and_the_field_stays_readable(language: str, said: str,
                                                                               masked: str) -> None:
    assert mask_secrets(said, language) == (masked, ["hunter2"])


@pytest.mark.parametrize(("language", "said", "masked"), PLACED)
def test_a_request_that_is_masked_already_stays_as_it_is(language: str, said: str, masked: str) -> None:
    assert mask_secrets(masked, language) == (masked, [])


@pytest.mark.parametrize(("language", "said"), [
    ("en", "type hello in the notes field"),
    ("en", "write something in the password manager"),
    ("es", "escribí ventas en la columna clave"),
    ("es", "poné luna en la clave"),
    ("es", "escribí hola en el campo de búsqueda"),
])
def test_ordinary_words_are_not_taken_for_a_password(language: str, said: str) -> None:
    assert mask_secrets(said, language) == (said, [])


@pytest.mark.parametrize(("language", "said"), [
    ("en", "use this passcode enter hunter2 swordfish"),
    ("es", "en contraseña ingresá luna hunter2 clave"),
])
def test_what_follows_a_doubtful_value_is_never_left_in_clear(language: str, said: str) -> None:
    masked, _ = mask_secrets(said, language)

    assert "hunter2" not in masked


def test_a_password_of_several_words_is_hidden_whole() -> None:
    assert mask_secrets("escribí perro azul en el campo de contraseña", "es") == (
        "escribí {secret.1} en el campo de contraseña", ["perro azul"])


@pytest.mark.parametrize("said", ["type . in the password field", "type '' in the password field"])
def test_a_field_said_with_no_value_hides_nothing(said: str) -> None:
    assert mask_secrets(said, "en") == (said, [])
