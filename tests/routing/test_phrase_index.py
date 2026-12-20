from __future__ import annotations

import random
from collections.abc import Sequence

import pytest

from runtime.fast import Router
from runtime.lang import available, fold, load
from runtime.phrases import PhraseIndex
from runtime.playback import starts


def _reference_starts(
    tokens: list[str],
    start: int,
    phrases: Sequence[tuple[str, ...]],
) -> int:
    for phrase in phrases:
        if tuple(tokens[start:start + len(phrase)]) == phrase:
            return len(phrase)

    return 0


def _folded_phrases(items: list[str] | None) -> list[tuple[str, ...]]:
    phrases = {tuple(fold(str(item)).split()) for item in items or []}
    return sorted((phrase for phrase in phrases if phrase), key=len, reverse=True)


def _probe_tokens(phrases: Sequence[tuple[str, ...]]) -> list[list[str]]:
    probes = [[], ["not", "a", "phrase"]]
    for phrase in phrases:
        words = list(phrase)
        probes.append(words)
        probes.append([*words, "extra"])
        if len(words) > 1:
            probes.append(words[:-1])

    return probes


@pytest.mark.parametrize("code", available())
def test_language_pack_phrases_match_the_reference(code: str) -> None:
    pack = Router().pack(code)
    data = load(code).fast

    for attribute, key in (("fillers", "fillers"), ("conj", "conjunctions")):
        phrases = getattr(pack, attribute)
        expected = _folded_phrases(data.get(key))

        assert isinstance(phrases, PhraseIndex)
        assert phrases == expected
        assert list(phrases) == expected
        assert len(phrases) == len(expected)

        for tokens in _probe_tokens(phrases):
            for start in range(-len(tokens) - 1, len(tokens) + 2):
                assert starts(tokens, start, phrases) == _reference_starts(tokens, start, phrases)


def test_phrase_index_keeps_sequence_behavior() -> None:
    ordered = [("abrí", "safari"), ("abrí",), ("che",)]

    indexed = PhraseIndex(ordered)

    assert indexed == ordered
    assert indexed[0] == ordered[0]
    assert indexed[-1] == ordered[-1]
    assert tuple(indexed[:2]) == tuple(ordered[:2])
    assert ("abrí",) in indexed
    assert list(reversed(indexed)) == list(reversed(ordered))


def test_injected_list_changes_are_seen_between_calls() -> None:
    phrases = [("open",)]

    assert starts(["abrí"], 0, phrases) == 0

    phrases.append(("abrí",))

    assert starts(["abrí"], 0, phrases) == 1

    phrases[0] = ("abrí", "safari")

    assert starts(["abrí", "safari"], 0, phrases) == 2


def test_plain_phrases_keep_their_order_when_several_match() -> None:
    phrases = [("abrí",), ("abrí", "safari")]

    assert starts(["abrí", "safari"], 0, phrases) == 1
    assert starts(["abrí", "safari"], 0, PhraseIndex(phrases)) == 1


def test_empty_and_negative_starts_match_the_reference() -> None:
    cases = [
        ([], 0, [("a",)]),
        (["a"], 0, [(), ("a",)]),
        (["a"], 0, [("a",), ()]),
        (["a"], -1, [("a",)]),
        (["a", "b"], -1, [("b",)]),
        (["a", "b", "c", "d", "e"], -5, [("a", "b")]),
    ]

    for tokens, start, phrases in cases:
        expected = _reference_starts(tokens, start, phrases)

        assert starts(tokens, start, phrases) == expected
        assert starts(tokens, start, PhraseIndex(phrases)) == expected


def test_matching_requires_whole_phrases_and_full_tokens() -> None:
    phrases = PhraseIndex([("abrí", "safari")])

    assert starts(["abrí"], 0, phrases) == 0
    assert starts(["abrí", "safar"], 0, phrases) == 0
    assert starts(["abrí", "safari"], 0, phrases) == 2


def _random_phrases(
    randomizer: random.Random,
    vocabulary: tuple[str, ...],
) -> list[tuple[str, ...]]:
    phrases: list[tuple[str, ...]] = []
    for _ in range(randomizer.randint(1, 25)):
        width = randomizer.randint(1, 4)
        phrase = tuple(randomizer.choice(vocabulary) for _ in range(width))
        if randomizer.random() < 0.15 and phrases:
            phrase = randomizer.choice(phrases)
        phrases.append(phrase)

    if randomizer.random() < 0.2:
        phrases.insert(randomizer.randint(0, len(phrases)), ())

    return phrases


def test_randomized_collections_match_the_reference() -> None:
    randomizer = random.Random(20261219)
    vocabulary = ("abrí", "safari", "la", "el", "y", "che", "por", "favor")

    for _ in range(200):
        phrases = _random_phrases(randomizer, vocabulary)
        tokens = [randomizer.choice(vocabulary) for _ in range(randomizer.randint(0, 8))]
        indexed = PhraseIndex(phrases)

        assert list(indexed) == phrases
        assert len(indexed) == len(phrases)

        for _ in range(4):
            start = randomizer.randint(-len(tokens) - 2, len(tokens) + 2)
            expected = _reference_starts(tokens, start, phrases)

            assert starts(tokens, start, phrases) == expected
            assert starts(tokens, start, indexed) == expected


@pytest.mark.parametrize("code", available())
def test_task_and_account_indexes_match_contiguous_sequences(code: str) -> None:
    pack = Router().pack(code)
    for phrases in (pack.task_markers, pack.account_words):
        for tokens in _probe_tokens(phrases):
            framing = ["alpha", *tokens, "omega"]
            expected = any(_reference_starts(framing, index, phrases) for index in range(len(framing)))
            assert phrases.occurs_in(framing) == expected
