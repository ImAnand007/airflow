from __future__ import annotations

from runtime import me


def test_a_longer_literal_wins_at_the_same_position():
    vault = me.Vault(profile_data={"name": "Ada Prueba", "city": "Prueba"}, secrets=[])

    assert vault.hide("Ada Prueba en Prueba") == "{me.name} en {me.city}"


def test_profile_wins_a_tie_with_a_secret_of_the_same_length():
    vault = me.Vault(profile_data={"name": "hunter2"}, secrets=["hunter2"])

    assert vault.hide("hunter2") == "{me.name}"


def test_a_generated_placeholder_is_not_processed_again():
    vault = me.Vault(profile_data={"name": "Ada Prueba"}, secrets=["name"])

    assert vault.hide("Ada Prueba") == "{me.name}"


def test_a_generated_profile_placeholder_is_not_processed_again():
    vault = me.Vault(profile_data={"name": "Ada Prueba", "street": "name"}, secrets=[])

    assert vault.hide("Ada Prueba") == "{me.name}"


def test_genuine_placeholders_are_left_unchanged():
    vault = me.Vault(profile_data={"email": "mail"}, secrets=["1"])

    assert vault.hide("{me.email} and {secret.1}") == "{me.email} and {secret.1}"


def test_a_case_variant_of_a_genuine_profile_placeholder_is_left_unchanged():
    vault = me.Vault(profile_data={"email": "mail"}, secrets=[])

    assert vault.hide("{me.EMAIL}") == "{me.EMAIL}"


def test_placeholder_like_text_with_a_secret_does_not_skip_the_value():
    vault = me.Vault(profile_data={}, secrets=["hunter2"])

    assert vault.hide("{me.hunter2}") == "{me.{secret.1}}"


def test_an_unknown_secret_placeholder_does_not_skip_the_value():
    vault = me.Vault(profile_data={}, secrets=["99"])

    assert vault.hide("{secret.99}") == "{secret.{secret.1}}"


def test_placeholder_like_text_with_a_profile_value_does_not_skip_the_value():
    vault = me.Vault(profile_data={"username": "adaprueba"}, secrets=[])

    assert vault.hide("{me.adaprueba}") == "{me.{me.username}}"


def test_regex_characters_in_values_are_masked_literally():
    vault = me.Vault(profile_data={"name": "a+b[c](d)?"}, secrets=["x.y*"])

    assert vault.hide("a+b[c](d)? and x.y*") == "{me.name} and {secret.1}"


def test_utf8_values_are_masked_with_original_indices():
    vault = me.Vault(profile_data={"name": "José Prueba"}, secrets=["contraseña"])

    assert vault.hide("Hola José Prueba, clave contraseña.") == "Hola {me.name}, clave {secret.1}."


def test_case_insensitive_profile_values_match_utf8():
    vault = me.Vault(profile_data={"email": "José.Prueba@Example.com"}, secrets=[])

    assert vault.hide("ENVIAR A JOSÉ.PRUEBA@EXAMPLE.COM") == "ENVIAR A {me.email}"


def test_case_sensitive_profile_values_keep_their_case():
    vault = me.Vault(profile_data={"name": "Ada Prueba"}, secrets=[])

    assert vault.hide("Ada Prueba and ada prueba") == "{me.name} and ada prueba"


def test_a_numeric_secret_is_masked():
    vault = me.Vault(profile_data={}, secrets=["4321"])

    assert vault.hide("pin 4321") == "pin {secret.1}"


def test_short_profile_values_stay_visible_but_short_secrets_are_masked():
    vault = me.Vault(profile_data={"zip": "123"}, secrets=["abc"])

    assert vault.hide("abc and 123") == "{secret.1} and 123"


def test_every_occurrence_of_a_value_is_masked():
    vault = me.Vault(profile_data={}, secrets=["hunter2"])

    assert vault.hide("hunter2/hunter2") == "{secret.1}/{secret.1}"


def test_a_value_cannot_cross_a_protected_placeholder():
    vault = me.Vault(profile_data={"note": "foo{secret.1"}, secrets=["hunter2"])

    assert vault.hide("foo{secret.1}") == "foo{secret.1}"
