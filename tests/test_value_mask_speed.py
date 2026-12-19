from __future__ import annotations

from runtime import me
from runtime.redaction.value_mask import LiteralMask, hide_literals


def test_a_long_text_masks_every_value():
    secrets = [f"secret{number}xyz" for number in range(1, 11)]
    vault = me.Vault(profile_data={"name": "Ada Prueba"}, secrets=secrets)
    text = ("hola Ada Prueba " + " ".join(secrets) + " ") * 200
    expected = (
        "hola {me.name} "
        + " ".join(f"{{secret.{number}}}" for number in range(1, 11))
        + " "
    ) * 200

    assert vault.hide(text) == expected


def test_a_repeated_one_character_literal_masks_the_whole_text():
    masks = [LiteralMask("a", "X", False)] * 1000

    assert hide_literals("a" * 10000, masks, {}) == "X" * 10000


def test_many_one_character_literals_mask_each_position():
    masks = [LiteralMask(character, f"<{character}>", False) for character in "abcdefghij"]
    text = "abcdefghij" * 1000
    expected = "".join(f"<{character}>" for character in "abcdefghij") * 1000

    assert hide_literals(text, masks, {}) == expected


def test_the_earliest_match_wins_over_a_later_longer_match():
    masks = [LiteralMask("bc", "LATER", False), LiteralMask("ab", "EARLIER", False)]

    assert hide_literals("abc", masks, {}) == "EARLIERc"


def test_the_longest_match_wins_at_the_same_position():
    masks = [LiteralMask("ab", "SHORT", False), LiteralMask("abc", "LONG", False)]

    assert hide_literals("abc", masks, {}) == "LONG"


def test_input_order_breaks_a_tie_at_the_same_position():
    masks = [LiteralMask("ab", "FIRST", False), LiteralMask("ab", "SECOND", False)]

    assert hide_literals("ab", masks, {}) == "FIRST"


def test_a_literal_crossing_a_protected_span_is_not_replaced():
    masks = [LiteralMask("foobar", "LONG", False), LiteralMask("foo", "SHORT", False)]

    assert hide_literals("foobar", masks, {3: 5}) == "foobar"


def test_a_literal_ending_at_a_protected_span_is_replaced():
    masks = [LiteralMask("foo", "SHORT", False)]

    assert hide_literals("foobar", masks, {3: 5}) == "SHORTbar"


def test_a_protected_span_wins_over_a_literal_starting_at_the_same_position():
    masks = [LiteralMask("secret", "X", False)]

    assert hide_literals("secret", masks, {0: 6}) == "secret"


def test_a_literal_inside_a_protected_span_is_not_replaced():
    masks = [LiteralMask("secret", "X", False)]

    assert hide_literals("a secret b", masks, {2: 8}) == "a secret b"


def test_case_insensitive_expansion_matches_only_the_same_original_length():
    assert hide_literals("ß", [LiteralMask("ß", "X", True)], {}) == "X"
    assert hide_literals("SS", [LiteralMask("ß", "X", True)], {}) == "SS"
    assert hide_literals("ß", [LiteralMask("ss", "X", True)], {}) == "ß"
    assert hide_literals("ßx", [LiteralMask("ss", "X", True)], {}) == "ßx"


def test_case_insensitive_matching_keeps_indices_after_expanding_characters():
    vault = me.Vault(profile_data={"email": "José.Prueba@Example.com"})

    assert vault.hide("İ JOSÉ.PRUEBA@EXAMPLE.COM") == "İ {me.email}"
    assert vault.hide("ß JOSÉ.PRUEBA@EXAMPLE.COM") == "ß {me.email}"


def test_empty_literals_are_ignored():
    masks = [LiteralMask("", "X", False), LiteralMask("a", "Y", False)]

    assert hide_literals("aba", masks, {}) == "YbY"
