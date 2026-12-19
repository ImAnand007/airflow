from __future__ import annotations

import numpy as np
import pytest

from transcription.base import SR
from transcription.stationary import is_stationary_noise

DURATION_SECONDS = 0.64
TONE_FREQUENCIES = (220.0, 440.0, 523.25)
CHORD_FREQUENCIES = (220.0, 330.0, 440.0)
TONE_AMPLITUDE = 0.05
VOICE_AMPLITUDE = 0.04
DC_OFFSETS = (0.001, -0.01)
MODULATION_HZ = 5.0
PITCH_START_HZ = 130.0
PITCH_END_HZ = 220.0
HARMONIC_COUNT = 6


def _time_axis() -> np.ndarray:
    sample_count = int(round(DURATION_SECONDS * SR))
    return np.arange(sample_count, dtype=np.float32) / SR


def _sinusoid(frequency: float, offset: float) -> np.ndarray:
    wave = TONE_AMPLITUDE * np.sin(2 * np.pi * frequency * _time_axis())
    return (wave + offset).astype(np.float32)


def _modulated_voice(offset: float) -> np.ndarray:
    times = _time_axis()
    frequencies = np.linspace(PITCH_START_HZ, PITCH_END_HZ, len(times), dtype=np.float32)
    phase = 2 * np.pi * np.cumsum(frequencies) / SR
    harmonics = np.arange(1, HARMONIC_COUNT + 1, dtype=np.float32)
    voice = np.sin(np.outer(phase, harmonics)) @ (1.0 / harmonics)
    envelope = 0.5 * (1.0 - np.cos(2 * np.pi * MODULATION_HZ * times))
    scaled = VOICE_AMPLITUDE * voice / np.max(np.abs(voice)) * envelope
    return (scaled + offset).astype(np.float32)


def _multiple_tones(frequencies: tuple[float, ...], offset: float) -> np.ndarray:
    times = _time_axis()
    wave = sum(np.sin(2 * np.pi * frequency * times) for frequency in frequencies)
    scaled = TONE_AMPLITUDE * wave / np.max(np.abs(wave))
    return (scaled + offset).astype(np.float32)


@pytest.mark.parametrize("frequency", TONE_FREQUENCIES)
@pytest.mark.parametrize("offset", DC_OFFSETS)
def test_pure_tone_with_dc_offset_is_stationary_like_unshifted_tone(frequency: float, offset: float) -> None:
    unshifted = _sinusoid(frequency, offset=0.0)
    shifted = _sinusoid(frequency, offset=offset)

    assert is_stationary_noise(unshifted) is True
    assert is_stationary_noise(shifted) is True


@pytest.mark.parametrize("offset", DC_OFFSETS)
def test_modulated_speech_like_voice_with_dc_offset_is_not_stationary_noise(offset: float) -> None:
    audio = _modulated_voice(offset)

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("offset", DC_OFFSETS)
def test_multiple_tones_with_dc_offset_are_not_stationary_noise(offset: float) -> None:
    audio = _multiple_tones(CHORD_FREQUENCIES, offset)

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("offset", DC_OFFSETS)
def test_constant_offset_alone_is_not_stationary_noise(offset: float) -> None:
    audio = np.full_like(_time_axis(), offset)

    assert is_stationary_noise(audio) is False
