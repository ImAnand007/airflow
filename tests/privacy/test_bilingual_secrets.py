from __future__ import annotations

from runtime import me


def test_a_spanish_password_announcement_is_masked_in_an_english_transcript():
    assert me.mask_secrets("mi contraseña es hola", "en") == (
        "mi contraseña es {secret.1}",
        ["hola"],
    )


def test_an_english_passcode_announcement_is_masked_in_a_spanish_transcript():
    assert me.mask_secrets("my passcode is 1234", "es") == (
        "my passcode is {secret.1}",
        ["1234"],
    )


def test_a_spanish_secret_before_the_announcement_is_masked_in_english():
    assert me.mask_secrets("hola es mi contraseña", "en") == (
        "{secret.1} es mi contraseña",
        ["hola"],
    )


def test_an_english_secret_before_the_announcement_is_masked_in_spanish():
    assert me.mask_secrets("1234 is my passcode", "es") == (
        "{secret.1} is my passcode",
        ["1234"],
    )


def test_a_multiword_spanish_secret_is_masked_in_an_english_transcript():
    assert me.mask_secrets("mi contraseña es perro gato", "en") == (
        "mi contraseña es {secret.1}",
        ["perro gato"],
    )


def test_a_multiword_english_secret_is_masked_in_a_spanish_transcript():
    assert me.mask_secrets("my password is correct horse battery staple", "es") == (
        "my password is {secret.1}",
        ["correct horse battery staple"],
    )


def test_mixed_language_credentials_are_masked():
    assert me.mask_secrets("my contraseña is 1234", "es") == (
        "my contraseña is {secret.1}",
        ["1234"],
    )
    assert me.mask_secrets("mi passcode es hola", "en") == (
        "mi passcode es {secret.1}",
        ["hola"],
    )


def test_an_english_for_phrase_is_masked_in_a_spanish_transcript():
    assert me.mask_secrets("password for email is hunter2", "es") == (
        "password for email is {secret.1}",
        ["hunter2"],
    )


def test_spanish_announcements_are_masked_independently_in_an_english_transcript():
    masked, secrets = me.mask_secrets("mi contraseña es hola y mi pin es 1234", "en")

    assert masked == "mi contraseña es {secret.1} y mi pin es {secret.2}"
    assert secrets == ["hola", "1234"]


def test_spanish_descriptive_words_are_not_secrets_in_an_english_transcript():
    assert me.mask_secrets("cambiá mi contraseña mañana", "en") == (
        "cambiá mi contraseña mañana",
        [],
    )


def test_english_descriptive_words_are_not_secrets_in_a_spanish_transcript():
    assert me.mask_secrets("change my password tomorrow", "es") == (
        "change my password tomorrow",
        [],
    )


def test_a_spanish_article_value_is_masked_in_an_english_transcript():
    assert me.mask_secrets("my password is la", "en") == (
        "my password is {secret.1}",
        ["la"],
    )


def test_an_english_article_value_is_masked_in_a_spanish_transcript():
    assert me.mask_secrets("mi contraseña es the", "es") == (
        "mi contraseña es {secret.1}",
        ["the"],
    )


def test_an_english_verb_value_is_masked_in_a_spanish_transcript():
    assert me.mask_secrets("mi contraseña es hola open", "es") == (
        "mi contraseña es {secret.1}",
        ["hola open"],
    )


def test_a_spanish_verb_value_is_masked_in_an_english_transcript():
    assert me.mask_secrets("my password is hola abrí", "en") == (
        "my password is {secret.1}",
        ["hola abrí"],
    )


def test_bilingual_masking_stays_idempotent():
    for lang, text in (
        ("en", "mi contraseña es hola"),
        ("es", "my passcode is 1234"),
        ("en", "hola es mi contraseña"),
        ("es", "1234 is my passcode"),
    ):
        masked, secrets = me.mask_secrets(text, lang)

        assert secrets
        assert me.mask_secrets(masked, lang) == (masked, [])
