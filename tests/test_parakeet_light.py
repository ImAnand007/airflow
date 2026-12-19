"""The lighter Parakeet backend: quantization settings and script masking.

No model, audio, GPU or microphone is touched: the joint network is a fake and only the pure
decision logic plus the wiring that installs it are exercised.
"""
from __future__ import annotations

import pytest

from transcription.parakeet import _quantize_model, _resolve_voice_settings
from transcription.scripts import (MaskedJoint, apply_script_mask, banned_token_mask, has_letter_outside_scripts,
                                   script_prefixes)


class FakeJoint:
    def __call__(self, encoder_output, predictor_output):
        raise AssertionError("the fake joint is never run")


class FakeModel:
    def __init__(self, vocabulary: list[str]):
        self.vocabulary = vocabulary
        self.joint = FakeJoint()


class ExplodingModel:
    @property
    def parameters(self):
        raise AssertionError("bits 0 must not read the parameters")


# ------------------------------------------------------------------ the per-token decision
def test_latin_letters_are_kept_under_latin():
    assert banned_token_mask(["hola", "año", "café"], ("latin",)) == [False, False, False, False]


def test_cyrillic_greek_and_cjk_letters_are_foreign_to_latin():
    assert banned_token_mask(["привет", "κόσμος", "中文"], ("latin",)) == [True, True, True, False]


def test_digits_punctuation_and_spaces_belong_to_every_script():
    assert banned_token_mask(["1", ".", " ", "2.5"], ("latin",)) == [False, False, False, False, False]


def test_a_token_mixing_scripts_is_foreign():
    assert has_letter_outside_scripts("holaПривет", ("LATIN",))


def test_allowed_script_keeps_only_its_own_letters():
    assert banned_token_mask(["中文", "abc"], ("cjk",)) == [False, True, False]


def test_empty_scripts_allow_every_token():
    assert banned_token_mask(["привет", "中文"], ()) == [False, False, False]


def test_unknown_script_name_raises():
    with pytest.raises(ValueError, match="klingon"):
        script_prefixes(("klingon",))


def test_several_scripts_are_accepted():
    assert script_prefixes(("latin", "cyrillic")) == ("LATIN", "CYRILLIC")


# ------------------------------------------------------------------ the mask on one instance
def test_script_mask_is_installed_on_one_instance_only():
    first = FakeModel(["hola", "привет"])
    second = FakeModel(["hola", "привет"])
    original = second.joint

    apply_script_mask(first, ("latin",))

    assert isinstance(first.joint, MaskedJoint)
    assert second.joint is original


def test_empty_scripts_install_no_mask():
    model = FakeModel(["привет"])
    original = model.joint

    apply_script_mask(model, ())

    assert model.joint is original


def test_a_vocabulary_without_foreign_tokens_installs_no_mask():
    model = FakeModel(["hola", "1"])
    original = model.joint

    apply_script_mask(model, ("latin",))

    assert model.joint is original


# ------------------------------------------------------------------ the settings and bits
def test_explicit_settings_win_over_the_configuration():
    settings = {"bits": 8, "scripts": ["latin"]}

    assert _resolve_voice_settings(0, (), settings) == (0, ())
    assert _resolve_voice_settings(4, None, settings) == (4, ("latin",))
    assert _resolve_voice_settings(None, ("cjk",), settings) == (8, ("cjk",))


def test_configuration_is_read_when_arguments_are_missing():
    settings = {"bits": 8, "scripts": ["latin"]}

    assert _resolve_voice_settings(None, None, settings) == (8, ("latin",))


def test_missing_configuration_keys_fall_back_to_zero_and_all_scripts():
    assert _resolve_voice_settings(None, None, {}) == (0, ())


def test_zero_bits_does_not_touch_the_model():
    _quantize_model(ExplodingModel(), 0)
