"""The hot-word trie and the joint-network bias, on their own: no model, GPU, audio or microphone.

Only the pure decisions are exercised (how a token spells, what it matches, which tokens get the
bonus) plus the wiring that installs the wrapper on a fake model.
"""
from __future__ import annotations

from transcription.bias import (BiasedJoint, HotList, HotWords, apply_hotword_bias, bonus_vector, surface,
                                token_surfaces, words_for)


class FakeJoint:
    def __call__(self, *args):
        raise AssertionError("the fake joint is never run")


class FakeModel:
    def __init__(self, vocabulary: list[str]):
        self.vocabulary = vocabulary
        self.joint = FakeJoint()


# ------------------------------------------------------------------ spelling and tokens
def test_the_word_mark_becomes_a_space_and_accents_fold():
    assert surface("\u2581Abrí.") == " abri"


def test_tokens_record_their_spelling_and_whether_they_open_a_word():
    assert token_surfaces(["\u2581abrí", "rí", "\u2581"]) == [(" abri", True), ("ri", False), (" ", True)]


# ------------------------------------------------------------------ matching one word at a time
def test_a_hot_word_is_matched_token_by_token():
    hot = HotWords(["abrí"])

    state = hot.advance(frozenset(), " ab", True)

    assert state
    assert hot.advance(state, "rí", False)
    assert not hot.advance(frozenset(), " zz", True)


def test_a_phrase_matches_across_its_words():
    hot = HotWords(["andá a github"])

    state = hot.advance(frozenset(), " anda", True)
    state = hot.advance(state, " a", True)
    state = hot.advance(state, " github", True)

    assert state


def test_the_blank_and_a_word_that_does_not_continue_get_no_bonus():
    surfaces = token_surfaces(["\u2581abrí", "\u2581aburrí", "rí"])

    values = bonus_vector(HotWords(["abrí"]), surfaces, frozenset(), 2.0)

    assert values[0] == 2.0            # "\u2581abrí" opens the hot word
    assert values[1] == 0.0            # "\u2581aburrí" opens another one
    assert values[2] == 0.0            # "rí" cannot open a word on its own
    assert values[-1] == 0.0           # the blank


def test_a_continuation_token_is_marked_only_mid_word():
    surfaces = token_surfaces(["\u2581ab", "rí", "\u2581rí"])
    hot = HotWords(["abrí"])
    state = hot.advance(frozenset(), " ab", True)

    values = bonus_vector(hot, surfaces, state, 2.0)

    assert values[0] == 2.0            # " ab" may still open a new hot word
    assert values[1] == 2.0            # "rí" finishes "abrí"
    assert values[2] == 0.0            # " rí" begins no hot word


# ------------------------------------------------------------------ the list is data
def test_the_list_gathers_verbs_sites_and_apps():
    words = words_for("es", apps=["Safari"])

    assert "abrí" in words
    assert "wikipedia" in words
    assert "Safari" in words


def test_the_bias_is_off_by_default():
    model = FakeModel(["\u2581abrí"])

    assert apply_hotword_bias(model, ["abrí"], 0) is None


def test_the_bias_wraps_the_joint_network():
    model = FakeModel(["\u2581abrí", "rí"])

    wrapper = apply_hotword_bias(model, ["abrí"], 3.0)

    assert isinstance(model.joint, BiasedJoint)
    assert wrapper is model.joint


# ------------------------------------------------------------------ the labels on screen, one utterance at a time
def screen_joint() -> BiasedJoint:
    return BiasedJoint(FakeJoint(), ["\u2581abrí", "\u2581bari", "loche", "\u2581x"], HotWords(["abrí"]), 2.0)


def test_a_hot_list_computes_each_state_once():
    hot_list = HotList(HotWords(["abrí"]), token_surfaces(["\u2581abrí"]), 2.0)

    assert hot_list.values_for(frozenset()) is hot_list.values_for(frozenset())


def test_no_labels_on_screen_give_no_hot_list():
    assert screen_joint().prepare([]) is None


def test_the_labels_on_screen_get_the_same_bonus_as_the_static_words():
    hot_list = screen_joint().prepare(["Bariloche"])

    assert hot_list.values_for(frozenset()) == [0.0, 2.0, 0.0, 0.0, 0.0]


def test_a_label_spelled_over_several_tokens_keeps_its_bonus():
    joint = screen_joint()
    joint.reset(joint.prepare(["Bariloche"]))

    joint._advance(1)

    assert joint.screen.values_for(joint.screen_state)[2] == 2.0
    assert not joint.state


def test_a_new_utterance_without_labels_drops_the_last_one():
    joint = screen_joint()
    joint.reset(joint.prepare(["Bariloche"]))

    joint.reset()

    assert joint.screen is None and not joint.screen_state
