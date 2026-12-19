from __future__ import annotations

from transcription.bias import HotWords, bonus_vector, token_surfaces


def test_a_punctuation_token_that_opens_a_word_does_not_match_the_root() -> None:
    hot = HotWords(["abrí"])

    state = hot.advance(frozenset(), "\u2581.", True)

    assert state == frozenset()


def test_a_continuation_token_gets_no_bonus_after_a_standalone_punctuation_token() -> None:
    hot = HotWords(["abrí"])
    state = hot.advance(frozenset(), "\u2581.", True)
    surfaces = token_surfaces(["abrí", "\u2581abrí"])

    values = bonus_vector(hot, surfaces, state, 2.0)

    assert values[0] == 0.0
    assert values[1] == 2.0
