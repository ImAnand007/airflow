from __future__ import annotations

from runtime import me


def test_a_spoken_secret_before_an_english_password_announcement_is_masked():
    assert me.mask_secrets("correct horse battery staple is my password", "en") == (
        "{secret.1} is my password",
        ["correct horse battery staple"],
    )


def test_a_spoken_secret_before_a_spanish_password_announcement_is_masked():
    assert me.mask_secrets("perro gato es mi contraseña", "es") == (
        "{secret.1} es mi contraseña",
        ["perro gato"],
    )


def test_a_multiword_secret_after_an_english_password_announcement_is_one_value():
    assert me.mask_secrets("my password is correct horse battery staple", "en") == (
        "my password is {secret.1}",
        ["correct horse battery staple"],
    )


def test_a_multiword_secret_after_a_spanish_password_announcement_is_one_value():
    assert me.mask_secrets("mi contraseña es perro gato", "es") == (
        "mi contraseña es {secret.1}",
        ["perro gato"],
    )


def test_a_password_for_an_account_is_masked_after_the_account_phrase():
    assert me.mask_secrets("password for email is hunter2", "en") == (
        "password for email is {secret.1}",
        ["hunter2"],
    )


def test_a_token_after_an_english_announcement_is_masked():
    assert me.mask_secrets("my token is abc123", "en") == ("my token is {secret.1}", ["abc123"])


def test_a_token_after_a_spanish_announcement_is_masked():
    assert me.mask_secrets("el token es abc123", "es") == ("el token es {secret.1}", ["abc123"])


def test_a_passphrase_after_an_announcement_is_masked():
    assert me.mask_secrets("my passphrase is correct horse battery staple", "en") == (
        "my passphrase is {secret.1}",
        ["correct horse battery staple"],
    )


def test_a_security_code_phrase_is_one_credential_term_in_english():
    assert me.mask_secrets("my security code is 1234", "en") == (
        "my security code is {secret.1}",
        ["1234"],
    )


def test_a_security_code_phrase_is_one_credential_term_in_spanish():
    assert me.mask_secrets("el código de seguridad es 1234", "es") == (
        "el código de seguridad es {secret.1}",
        ["1234"],
    )


def test_a_secret_before_a_security_code_phrase_is_masked():
    assert me.mask_secrets("1234 es mi código de seguridad", "es") == (
        "{secret.1} es mi código de seguridad",
        ["1234"],
    )


def test_a_spanish_passphrase_phrase_wraps_the_value():
    assert me.mask_secrets("mi frase de contraseña es perro gato", "es") == (
        "mi frase de contraseña es {secret.1}",
        ["perro gato"],
    )


def test_masking_the_same_text_twice_keeps_placeholders_and_returns_no_new_secrets():
    for lang, text in (
        ("en", "my password is correct horse battery staple"),
        ("en", "correct horse battery staple is my password"),
        ("es", "perro gato es mi contraseña"),
        ("en", "password: hunter2"),
    ):
        masked, secrets = me.mask_secrets(text, lang)

        assert secrets
        assert me.mask_secrets(masked, lang) == (masked, [])


def test_already_masked_placeholders_stay_unchanged():
    assert me.mask_secrets("{secret.1} is my password", "en") == ("{secret.1} is my password", [])
    assert me.mask_secrets("{secret.1} es mi contraseña", "es") == (
        "{secret.1} es mi contraseña",
        [],
    )


def test_existing_placeholders_stay_unchanged():
    assert me.mask_secrets("my password is {me.email}", "en") == ("my password is {me.email}", [])
    assert me.mask_secrets("fill {me.email} and use {secret.1}", "en") == (
        "fill {me.email} and use {secret.1}",
        [],
    )


def test_a_quoted_secret_before_the_announcement_keeps_its_inner_value():
    assert me.mask_secrets('"correct horse" is my password', "en") == (
        "{secret.1} is my password",
        ["correct horse"],
    )


def test_a_quoted_secret_after_the_announcement_keeps_its_inner_value():
    assert me.mask_secrets('my password is "correct horse"', "en") == (
        "my password is {secret.1}",
        ["correct horse"],
    )


def test_open_password_settings_is_not_a_spoken_secret():
    assert me.mask_secrets("open password settings", "en") == ("open password settings", [])


def test_other_password_nouns_without_an_announcement_are_not_masked():
    assert me.mask_secrets("change my password tomorrow", "en") == ("change my password tomorrow", [])
    assert me.mask_secrets("abrí la configuración de contraseña", "es") == (
        "abrí la configuración de contraseña",
        [],
    )


def test_an_ambiguous_question_is_not_treated_as_an_announcement():
    assert me.mask_secrets("what is my password", "en") == ("what is my password", [])


def test_unrelated_verbs_after_a_secret_are_not_stored_as_its_value():
    assert me.mask_secrets("my password is hunter2 open Safari", "en") == (
        "my password is {secret.1} open Safari",
        ["hunter2"],
    )


def test_a_clause_verb_before_the_secret_is_not_stored_as_its_value():
    assert me.mask_secrets("open Safari and correct horse battery staple is my password", "en") == (
        "open Safari and {secret.1} is my password",
        ["correct horse battery staple"],
    )


def test_separate_clauses_are_masked_independently():
    masked, secrets = me.mask_secrets(
        "correct horse battery staple is my password and my pin is 1234", "en"
    )

    assert masked == "{secret.1} is my password and my pin is {secret.2}"
    assert secrets == ["correct horse battery staple", "1234"]


def test_separate_announcements_without_a_conjunction_are_masked_independently():
    masked, secrets = me.mask_secrets("my token is abc123 my pin is 4321", "en")

    assert masked == "my token is {secret.1} my pin is {secret.2}"
    assert secrets == ["abc123", "4321"]


def test_a_value_ending_in_punctuation_keeps_the_punctuation_outside():
    assert me.mask_secrets("my password is hunter2, open Safari", "en") == (
        "my password is {secret.1}, open Safari",
        ["hunter2"],
    )


def test_an_empty_input_returns_no_secrets():
    assert me.mask_secrets("", "en") == ("", [])
