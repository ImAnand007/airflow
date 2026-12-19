from __future__ import annotations

import pytest

from runtime import me


def test_renumber_leaves_malformed_secret_placeholders_unchanged():
    vault = me.Vault(secrets=["aaa"])

    masked = "{secret.} {secret.-1} {secret.abc} {secret.1x} {secret..1} {secret.1"

    assert vault.renumber(masked, ["aaa"]) == masked


def test_renumber_leaves_unrelated_placeholders_unchanged():
    vault = me.Vault(profile_data={"email": "ada.prueba@example.com"}, secrets=["aaa"])

    masked = "send {me.email} and {other.value} with {secret}"

    assert vault.renumber(masked, ["aaa"]) == masked


def test_renumber_rejects_zero_and_leading_zero_indices():
    vault = me.Vault(secrets=["aaa", "bbb"])

    masked = "{secret.0} {secret.00} {secret.01}"

    assert vault.renumber(masked, ["bbb", "aaa"]) == masked


def test_renumber_leaves_an_out_of_range_index_unchanged():
    vault = me.Vault(secrets=["aaa"])

    masked = "{secret.1} {secret.2} {secret.999999999999999999999999999999999}"

    assert vault.renumber(masked, ["aaa"]) == masked


def test_renumber_does_not_parse_an_oversized_index():
    vault = me.Vault(secrets=["aaa"])
    oversized = "{secret." + "1" * 10_000 + "}"

    assert vault.renumber(oversized, ["aaa"]) == oversized


def test_renumber_leaves_a_secret_not_remembered_in_the_vault_unchanged():
    vault = me.Vault(secrets=["aaa"])

    assert vault.renumber("{secret.1}", ["bbb"]) == "{secret.1}"


def test_renumber_still_rewrites_valid_placeholders_beside_invalid_ones():
    vault = me.Vault(secrets=["aaa", "bbb"])
    masked = "{secret.1} {secret.0} {me.email} {secret.2} {secret.3}"

    assert vault.renumber(masked, ["bbb", "aaa"]) == "{secret.2} {secret.0} {me.email} {secret.1} {secret.3}"


def test_fill_reports_an_oversized_secret_index_as_missing_without_the_value():
    vault = me.Vault(secrets=["hunter2"])
    name = "secret." + "9" * 10_000

    with pytest.raises(me.Missing) as caught:
        vault.fill("{" + name + "}")

    assert caught.value.name == name
    assert "hunter2" not in str(caught.value)


def test_fill_treats_a_leading_zero_secret_index_as_missing():
    vault = me.Vault(secrets=["aaa", "bbb"])

    with pytest.raises(me.Missing) as caught:
        vault.fill("{secret.01}")

    assert caught.value.name == "secret.01"
