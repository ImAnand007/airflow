from __future__ import annotations

from runtime import lang as L
from transcription.bias import BiasedJoint, HotList, HotWords, bonus_vector, surface, token_surfaces

VOCABULARY = [
    "\u2581abr\u00ed",
    "r\u00ed",
    "\u2581ab",
    "\u2581and\u00e1",
    " a",
    "\u2581github",
    "hub",
    "\u2581\u00f1and\u00fa",
    "\u2581.",
    ".",
    " ",
    "\u2581",
    "\u2581TM",
    "\u2581\u2122",
    "\u2581C",
    "\u2581\u2103",
    "\u2581\u03d2",
    "\u2581\u03f2",
    "\u2581Abr\u00ed",
    "\u2581a-b",
    "\u2581\u4f60\u597d",
    "\u2581bariloche",
]
STATIC_WORDS = ["abr\u00ed", "and\u00e1 a github", "\u00f1and\u00fa", "TM", "C", "\u03a5", "Bariloche"]
SCREEN_WORDS = ["and\u00e1 a github", "abril"]


class FakeJoint:
    def __call__(self, *args) -> object:
        raise AssertionError("the fake joint is never run")


def slow_surface(text: str) -> str:
    folded = L.fold(text).replace("\u2581", " ")
    return "".join(character for character in folded if character.isalnum() or character == " ")


def reachable_states(hot: HotWords, surfaces: list[tuple[str, bool]]) -> list[frozenset[int]]:
    states = {frozenset()}
    for text, starts_word in surfaces:
        states.add(hot.advance(frozenset(), text, starts_word))
    first = list(states)
    for state in first:
        for text, starts_word in surfaces:
            states.add(hot.advance(state, text, starts_word))
    return sorted(states, key=lambda state: sorted(state))


def test_the_prepared_bonus_vector_matches_direct_bonus_vector_for_every_state() -> None:
    surfaces = token_surfaces(VOCABULARY)
    hot = HotWords(STATIC_WORDS)
    hot_list = HotList(hot, surfaces, 2.5)

    for state in reachable_states(hot, surfaces):
        expected = bonus_vector(hot, surfaces, state, 2.5, hot_list.tokens)

        assert hot_list.values_for(state) == expected


def test_a_token_whose_folded_form_changes_again_keeps_its_old_match() -> None:
    vocabulary = ["\u2581\u2122", "\u2581\u2103"]
    surfaces = token_surfaces(vocabulary)

    assert surfaces == [(" TM", True), (" C", True)]

    for hot_word, token in (("\u2122", 0), ("\u2103", 1)):
        hot = HotWords([hot_word])
        hot_list = HotList(hot, surfaces, 2.0)
        text, starts_word = surfaces[token]

        assert hot_list.tokens == [token]
        assert hot.advance(frozenset(), text, starts_word) == frozenset()
        assert hot_list.values_for(frozenset())[token] == 0.0


def test_the_folded_ascii_fast_path_matches_the_full_folding() -> None:
    texts = [
        "",
        " abri",
        "0 9",
        "   ",
        " ABC",
        "abri.",
        "\u2581Abr\u00ed",
        "\u2581\u00f1and\u00fa",
        "\u2581\u2122",
        "\u2581\u2103",
        "\u2581\u03d2",
        "\u2581\u03f2",
        "\u2581\u4f60\u597d",
    ]

    for text in texts:
        assert surface(text) == slow_surface(text)


def advance_sequences() -> list[list[int]]:
    surfaces = token_surfaces(VOCABULARY)
    single_tokens = [[token] for token in range(len(surfaces) + 1)]
    phrase = [0, 3, 4, 5]
    repeated = [13, 13, 14, 13]
    return single_tokens + [phrase, repeated, [len(surfaces)], [len(surfaces), 0, 1]]


def test_advancing_the_joint_matches_direct_advance_for_every_sequence() -> None:
    surfaces = token_surfaces(VOCABULARY)
    static = HotWords(STATIC_WORDS)
    screen = HotWords(SCREEN_WORDS)

    for tokens in advance_sequences():
        joint = BiasedJoint(FakeJoint(), VOCABULARY, HotWords(STATIC_WORDS), 2.0)
        joint.reset(joint.prepare(SCREEN_WORDS))
        state: frozenset[int] = frozenset()
        screen_state: frozenset[int] = frozenset()

        for token in tokens:
            joint._advance(token)
            if token < len(surfaces):
                text, starts_word = surfaces[token]
                state = static.advance(state, text, starts_word)
                screen_state = screen.advance(screen_state, text, starts_word)

            assert joint.state == state
            assert joint.screen_state == screen_state
