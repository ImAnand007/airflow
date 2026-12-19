from __future__ import annotations

import random

from transcription.bias import BiasedJoint, HotList, HotWords, surface, token_surfaces
from transcription.token_index import TokenIndex

TOKEN_PIECES = ["", " ", "\u2581", "\u2581ab", "ab", "r\u00ed", "\u2581Abr\u00ed.", ".", " a", "github", "hub"]


class FakeJoint:
    def __call__(self, *args: object) -> object:
        raise AssertionError("the fake joint is never run")


def matching_tokens(words: list[str], vocabulary: list[str]) -> list[int]:
    """The tokens both implementations report as interesting."""
    surfaces = token_surfaces(vocabulary)
    haystack = " ".join(surface(word) for word in words)
    actual = TokenIndex(surfaces).interesting(haystack)

    assert actual == HotWords(words).interesting(surfaces)

    return actual


def test_empty_tokens_and_empty_words_never_enter_the_index() -> None:
    vocabulary = ["", " ", "\u2581", "\u2581.", "."]
    surfaces = token_surfaces(vocabulary)

    assert TokenIndex(surfaces).interesting("abri") == []
    assert TokenIndex([]).interesting("abri") == []
    assert matching_tokens([""], vocabulary) == []


def test_boundaries_match_prefixes_and_suffixes_only_inside_the_haystack() -> None:
    vocabulary = ["\u2581abr\u00ed", "abri", "abric", "xabri", "bri", "\u2581", "\u2581."]

    assert matching_tokens(["abr\u00ed"], vocabulary) == [0, 1, 4]


def test_accents_and_punctuation_fold_before_matching() -> None:
    vocabulary = ["\u2581ABR\u00cd.", "r\u00ed", "\u2581.", ".", "\u2581abr\u00ed"]

    assert matching_tokens(["abr\u00ed."], vocabulary) == [0, 1, 4]


def test_duplicate_tokens_and_words_each_keep_their_own_match() -> None:
    vocabulary = ["\u2581abr\u00ed", "abr\u00ed", "r\u00ed", "\u2581abr\u00ed"]

    assert matching_tokens(["abr\u00ed", "abr\u00ed"], vocabulary) == [0, 1, 2, 3]


def test_phrase_separators_partition_words_for_matching() -> None:
    vocabulary = ["\u2581anda a", "\u2581andaa", "\u2581a github", "\u2581anda  a", "\u2581github"]

    assert matching_tokens(["and\u00e1", "a", "github"], vocabulary) == [0, 2, 4]


def test_overlapping_token_matches_are_all_reported() -> None:
    vocabulary = ["\u2581abri", "bri", "ri", "\u2581ab", "a", "\u2581abril", "ril", "brilx"]

    assert matching_tokens(["abril"], vocabulary) == [0, 1, 2, 3, 4, 5, 6]


def test_reusing_the_index_for_repeated_calls_keeps_results_independent() -> None:
    vocabulary = ["\u2581abri", "\u2581bariloche", "loche", "\u2581x"]
    index = TokenIndex(token_surfaces(vocabulary))
    expected_first = matching_tokens(["abr\u00ed"], vocabulary)
    expected_second = matching_tokens(["Bariloche"], vocabulary)

    first = index.interesting(surface("abr\u00ed"))
    second = index.interesting(surface("Bariloche"))

    assert first == expected_first == [0]
    assert second == expected_second == [1, 2]
    assert index.interesting(surface("abr\u00ed")) == first
    assert index.interesting(surface("Bariloche")) == second


def test_random_small_vocabularies_match_direct_matching() -> None:
    generator = random.Random(11)

    for _ in range(60):
        vocabulary = [generator.choice(TOKEN_PIECES) for _ in range(generator.randint(0, 8))]
        words = [generator.choice(TOKEN_PIECES) for _ in range(generator.randint(0, 4))]

        matching_tokens(words, vocabulary)


def test_preparing_labels_repeatedly_matches_a_manual_hot_list() -> None:
    vocabulary = ["\u2581abr\u00ed", "r\u00ed", "\u2581bariloche", "loche", "\u2581x"]
    words = ["abr\u00ed", "Bariloche"]
    surfaces = token_surfaces(vocabulary)
    joint = BiasedJoint(FakeJoint(), vocabulary, HotWords(["hola"]), 2.0)
    manual = HotList(HotWords(words), surfaces, 2)

    assert manual.tokens == [0, 1, 2, 3]

    for _ in range(3):
        prepared = joint.prepare(words)

        assert isinstance(prepared, HotList)
        assert prepared.tokens == manual.tokens
        assert prepared.values_for(frozenset()) == manual.values_for(frozenset())
