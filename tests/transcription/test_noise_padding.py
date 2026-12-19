from __future__ import annotations

import numpy as np
import pytest

from transcription.stationary import is_stationary_noise

SAMPLE_RATE = 16000
SIGNAL_SAMPLES = int(SAMPLE_RATE * 0.65)
PADDING = np.zeros(SAMPLE_RATE // 2, dtype=np.float32)


def build_white_noise(samples: int, standard_deviation: float = 0.02) -> np.ndarray:
    generator = np.random.default_rng(42)
    return generator.normal(0.0, standard_deviation, samples).astype(np.float32)


def build_pure_tone(samples: int, frequency: float = 440.0, amplitude: float = 0.05) -> np.ndarray:
    time = np.arange(samples, dtype=np.float64) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * frequency * time)).astype(np.float32)


def pad_with_zeros(signal: np.ndarray) -> np.ndarray:
    return np.concatenate((PADDING, signal.astype(np.float32), PADDING))


def build_vowel(samples: int, amplitude: float, mixed_with_noise: bool) -> np.ndarray:
    time = np.arange(samples, dtype=np.float64) / SAMPLE_RATE
    harmonics = sum(np.sin(2 * np.pi * 160.0 * index * time) / index for index in range(1, 7))
    envelope = np.sin(np.linspace(0.0, np.pi, samples)) ** 2
    signal = amplitude * envelope * harmonics
    if mixed_with_noise:
        signal = signal + build_white_noise(samples)
    return signal.astype(np.float32)


def test_exactly_zero_padded_white_noise_is_stationary_noise() -> None:
    audio = pad_with_zeros(build_white_noise(SIGNAL_SAMPLES))

    assert is_stationary_noise(audio) is True


def test_exactly_zero_padded_pure_tone_is_stationary_noise() -> None:
    audio = pad_with_zeros(build_pure_tone(SIGNAL_SAMPLES))

    assert is_stationary_noise(audio) is True


@pytest.mark.parametrize("with_padding", [False, True], ids=["raw", "padded"])
def test_a_100ms_signal_is_not_stationary_noise_even_with_padding(with_padding: bool) -> None:
    short_signal = build_white_noise(int(SAMPLE_RATE * 0.1))
    audio = pad_with_zeros(short_signal) if with_padding else short_signal

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize(
    "constant_signal",
    [np.zeros(SIGNAL_SAMPLES, dtype=np.float32), np.full(SIGNAL_SAMPLES, 0.05, dtype=np.float32)],
    ids=["silence", "dc-offset"],
)
def test_constant_signals_are_not_stationary_noise(constant_signal: np.ndarray) -> None:
    assert is_stationary_noise(pad_with_zeros(constant_signal)) is False


def test_white_noise_with_an_interior_gap_is_not_stationary_noise() -> None:
    signal = build_white_noise(SIGNAL_SAMPLES)
    gap_start = SIGNAL_SAMPLES // 2
    signal[gap_start : gap_start + SAMPLE_RATE // 10] = 0.0

    assert is_stationary_noise(pad_with_zeros(signal)) is False


def test_vowel_harmonics_mixed_with_noise_are_not_stationary_noise() -> None:
    audio = pad_with_zeros(build_vowel(SIGNAL_SAMPLES, amplitude=0.04, mixed_with_noise=True))

    assert is_stationary_noise(audio) is False


def test_a_quiet_syllable_is_not_stationary_noise() -> None:
    audio = pad_with_zeros(build_vowel(SIGNAL_SAMPLES, amplitude=0.004, mixed_with_noise=False))

    assert is_stationary_noise(audio) is False


def test_input_samples_are_not_modified() -> None:
    audio = pad_with_zeros(build_pure_tone(SIGNAL_SAMPLES))
    original = audio.copy()

    is_stationary_noise(audio)

    assert np.array_equal(audio, original)
    assert audio.dtype == np.float32
