from __future__ import annotations

import numpy as np
import pytest

from transcription.base import SR
from transcription.stationary import is_stationary_noise

DURATION_SECONDS = 0.65
TONE_AMPLITUDE = 0.05
VOICE_AMPLITUDE = 0.04
LOW_FREQUENCY_TONES = (
    (50.0, 0.25, 0.0),
    (50.0, 0.25, 0.4),
    (60.0, 0.24, 0.3),
    (80.0, 0.32, 0.0),
    (80.0, 0.32, -0.3),
)
DC_OFFSETS = (0.0, 0.08, -0.05)
CHIRP_FREQUENCIES = ((50.0, 200.0), (45.0, 95.0))


def _sample_times(duration_seconds: float) -> np.ndarray:
    sample_count = int(round(duration_seconds * SR))
    return np.arange(sample_count, dtype=np.float64) / SR


def _sine_wave(frequency: float, duration_seconds: float, phase: float = 0.0) -> np.ndarray:
    radians = 2 * np.pi * frequency * _sample_times(duration_seconds) + phase
    return TONE_AMPLITUDE * np.sin(radians)


def _harmonic_voice(amplitude: float, harmonic_count: int = 8) -> np.ndarray:
    harmonics = np.arange(1, harmonic_count + 1, dtype=np.float64)
    phases = np.outer(_sample_times(DURATION_SECONDS), harmonics * 130.0)
    voice = np.sin(2 * np.pi * phases) @ (1.0 / harmonics)
    return amplitude * voice / np.max(np.abs(voice))


def _chirp(start_frequency: float, end_frequency: float) -> np.ndarray:
    times = _sample_times(DURATION_SECONDS)
    frequencies = np.linspace(start_frequency, end_frequency, times.size)
    phase = 2 * np.pi * np.cumsum(frequencies) / SR
    return TONE_AMPLITUDE * np.sin(phase)


@pytest.mark.parametrize("offset", DC_OFFSETS)
@pytest.mark.parametrize("tone", LOW_FREQUENCY_TONES)
def test_short_low_frequency_tone_is_stationary_noise(tone: tuple[float, float, float], offset: float) -> None:
    frequency, duration_seconds, phase = tone
    audio = (_sine_wave(frequency, duration_seconds, phase) + offset).astype(np.float32)

    assert is_stationary_noise(audio) is True


def test_voice_harmonics_over_low_tone_are_not_stationary_noise() -> None:
    audio = (_harmonic_voice(VOICE_AMPLITUDE) + _sine_wave(50.0, DURATION_SECONDS)).astype(np.float32)

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("frequencies", CHIRP_FREQUENCIES)
def test_low_frequency_chirp_is_not_stationary_noise(frequencies: tuple[float, float]) -> None:
    audio = _chirp(*frequencies).astype(np.float32)

    assert is_stationary_noise(audio) is False


def test_linear_ramp_is_not_stationary_noise() -> None:
    audio = np.linspace(-TONE_AMPLITUDE, TONE_AMPLITUDE, _sample_times(DURATION_SECONDS).size)

    assert is_stationary_noise(audio.astype(np.float32)) is False


def test_tone_with_changing_offset_is_not_stationary_noise() -> None:
    drift = np.linspace(-0.06, 0.06, _sample_times(DURATION_SECONDS).size)
    audio = (_sine_wave(50.0, DURATION_SECONDS) + drift).astype(np.float32)

    assert is_stationary_noise(audio) is False
