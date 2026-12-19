from __future__ import annotations

import numpy as np
import pytest

from transcription.base import SR
from transcription.stationary import is_stationary_noise

DURATION_SECONDS = 0.65
SHORT_DURATION_SECONDS = 0.15
TONE_DURATION_SECONDS = 0.32
TONE_FREQUENCIES = (220.0, 440.0, 540.0)
NOISE_AMPLITUDE = 0.02
TONE_AMPLITUDE = 0.05
SPEECH_AMPLITUDES = (0.005, 0.02, 0.05)
CHORDS = ((430.0, 445.0), (431.0, 432.0), (220.0, 330.0, 440.0), (261.63, 329.63, 392.0))


def time_axis(duration_seconds: float) -> np.ndarray:
    return np.arange(int(round(duration_seconds * SR)), dtype=np.float32) / SR


def white_noise(duration_seconds: float, amplitude: float = NOISE_AMPLITUDE, seed: int = 42) -> np.ndarray:
    samples = np.random.default_rng(seed).standard_normal(len(time_axis(duration_seconds)))
    return (amplitude * samples).astype(np.float32)


def sinusoid(frequency: float, duration_seconds: float, amplitude: float = TONE_AMPLITUDE) -> np.ndarray:
    wave = np.sin(2 * np.pi * frequency * time_axis(duration_seconds))
    return (amplitude * wave).astype(np.float32)


def harmonic_voice(fundamental: float, amplitude: float, harmonic_count: int = 8) -> np.ndarray:
    harmonics = np.arange(1, harmonic_count + 1, dtype=np.float32)
    phases = np.outer(time_axis(DURATION_SECONDS), harmonics * fundamental)
    voice = np.sin(2 * np.pi * phases) @ (1.0 / harmonics)
    return (amplitude * voice / np.max(np.abs(voice))).astype(np.float32)


def chord(frequencies: tuple[float, ...]) -> np.ndarray:
    times = time_axis(DURATION_SECONDS)
    wave = sum(np.sin(2 * np.pi * frequency * times) for frequency in frequencies)
    return (0.06 * wave / np.max(np.abs(wave))).astype(np.float32)


def noise_with_burst() -> np.ndarray:
    times = time_axis(DURATION_SECONDS)
    window = np.exp(-0.5 * ((times - DURATION_SECONDS / 2) / 0.05) ** 2)
    burst = harmonic_voice(fundamental=145.0, amplitude=0.08)
    return (white_noise(DURATION_SECONDS) + burst * window).astype(np.float32)


def test_sustained_gaussian_white_noise_is_stationary_noise() -> None:
    audio = white_noise(DURATION_SECONDS, amplitude=NOISE_AMPLITUDE, seed=42)

    assert is_stationary_noise(audio) is True


@pytest.mark.parametrize("frequency", TONE_FREQUENCIES)
@pytest.mark.parametrize("duration_seconds", [TONE_DURATION_SECONDS, DURATION_SECONDS])
def test_sustained_single_tone_is_stationary_noise(frequency: float, duration_seconds: float) -> None:
    audio = sinusoid(frequency, duration_seconds)

    assert is_stationary_noise(audio) is True


@pytest.mark.parametrize(
    "audio", [white_noise(SHORT_DURATION_SECONDS), sinusoid(220.0, SHORT_DURATION_SECONDS)], ids=["noise", "tone"]
)
def test_audio_shorter_than_160_ms_is_not_stationary_noise(audio: np.ndarray) -> None:
    assert is_stationary_noise(audio) is False


def test_digital_silence_is_not_stationary_noise() -> None:
    audio = np.zeros_like(time_axis(DURATION_SECONDS))

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("offset", [0.02, -0.02])
def test_constant_offset_is_not_stationary_noise(offset: float) -> None:
    audio = np.full_like(time_axis(DURATION_SECONDS), offset)

    assert is_stationary_noise(audio) is False


def test_impulse_train_is_not_stationary_noise() -> None:
    audio = np.zeros_like(time_axis(DURATION_SECONDS))
    audio[::SR // 16] = 0.8

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("amplitude", SPEECH_AMPLITUDES)
def test_synthetic_speech_harmonics_at_low_volumes_are_not_stationary_noise(amplitude: float) -> None:
    audio = harmonic_voice(fundamental=130.0, amplitude=amplitude)

    assert is_stationary_noise(audio) is False


def test_modulated_syllables_are_not_stationary_noise() -> None:
    times = time_axis(DURATION_SECONDS)
    envelope = 0.5 * (1.0 - np.cos(2 * np.pi * 5.0 * times))
    audio = harmonic_voice(fundamental=140.0, amplitude=0.04) * envelope

    assert is_stationary_noise(audio) is False


def test_changing_pitch_is_not_stationary_noise() -> None:
    times = time_axis(DURATION_SECONDS)
    frequencies = np.linspace(120.0, 220.0, len(times), dtype=np.float32)
    phase = 2 * np.pi * np.cumsum(frequencies) / SR
    harmonics = np.arange(1, 7, dtype=np.float32)
    voice = np.sin(np.outer(phase, harmonics)) @ (1.0 / harmonics)
    audio = (0.03 * voice / np.max(np.abs(voice))).astype(np.float32)

    assert is_stationary_noise(audio) is False


@pytest.mark.parametrize("frequencies", CHORDS)
def test_chords_are_not_stationary_noise(frequencies: tuple[float, ...]) -> None:
    audio = chord(frequencies)

    assert is_stationary_noise(audio) is False


def test_speech_like_burst_inside_flat_noise_is_not_stationary_noise() -> None:
    audio = noise_with_burst()

    assert is_stationary_noise(audio) is False


def test_voice_mixed_with_tone_is_not_stationary_noise() -> None:
    voice = harmonic_voice(fundamental=130.0, amplitude=NOISE_AMPLITUDE)
    tone = sinusoid(440.0, DURATION_SECONDS, amplitude=NOISE_AMPLITUDE)
    audio = (voice + tone).astype(np.float32)

    assert is_stationary_noise(audio) is False


def test_short_harmonics_under_white_noise_are_kept() -> None:
    times = time_axis(DURATION_SECONDS)
    envelope = np.exp(-0.5 * ((times - DURATION_SECONDS / 2) / 0.02) ** 2)
    frequencies = range(250, 1251, 125)
    harmonics = sum(np.sin(2 * np.pi * frequency * times) for frequency in frequencies)
    burst = 0.016 * harmonics / np.sqrt(len(frequencies)) * envelope

    for seed in range(20):
        samples = white_noise(DURATION_SECONDS, seed=seed) + burst
        assert not is_stationary_noise(samples), seed
