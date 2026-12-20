from __future__ import annotations

import numpy as np
import pytest

from runtime.realtime.resample import level, pcm16, resample, samples_of_pcm16, to_pcm16

MICROPHONE_RATE = 16000
BACKEND_RATE = 24000


def test_resampling_keeps_the_duration_of_the_audio() -> None:
    samples = np.zeros(MICROPHONE_RATE, dtype=np.float32)

    out = resample(samples, MICROPHONE_RATE, BACKEND_RATE)

    assert out.size == BACKEND_RATE


def test_samples_at_the_same_rate_are_given_back_unchanged() -> None:
    samples = np.linspace(-1.0, 1.0, 800, dtype=np.float32)

    out = resample(samples, MICROPHONE_RATE, MICROPHONE_RATE)

    assert np.array_equal(out, samples)


def test_resampling_keeps_a_steady_signal() -> None:
    samples = np.full(480, 0.5, dtype=np.float32)

    out = resample(samples, MICROPHONE_RATE, BACKEND_RATE)

    assert np.allclose(out, 0.5, atol=1e-6)


def test_an_empty_chunk_carries_no_audio() -> None:
    empty = np.zeros(0, dtype=np.float32)

    assert resample(empty, MICROPHONE_RATE, BACKEND_RATE).size == 0
    assert to_pcm16(empty, MICROPHONE_RATE, BACKEND_RATE) == b""


def test_a_rate_that_is_not_positive_is_refused() -> None:
    with pytest.raises(ValueError):
        resample(np.zeros(8, dtype=np.float32), 0, BACKEND_RATE)


def test_microphone_audio_is_sixteen_bit_mono_at_the_backend_rate() -> None:
    pcm = to_pcm16(np.zeros(MICROPHONE_RATE // 10, dtype=np.float32), MICROPHONE_RATE, BACKEND_RATE)

    assert len(pcm) == (BACKEND_RATE // 10) * 2


def test_a_sample_beyond_the_range_is_clipped() -> None:
    values = np.frombuffer(pcm16(np.array([2.0, -2.0], dtype=np.float32)), dtype=np.int16)

    assert values.tolist() == [32767, -32767]


def test_float_samples_survive_a_round_trip_through_pcm16() -> None:
    samples = np.array([0.0, 0.5, -0.5], dtype=np.float32)

    back = samples_of_pcm16(pcm16(samples))

    assert np.allclose(back, samples, atol=1e-4)


def test_the_level_of_silence_is_zero() -> None:
    assert level(np.zeros(160, dtype=np.float32)) == 0.0


def test_the_level_of_a_full_scale_signal_is_one() -> None:
    assert level(np.ones(160, dtype=np.float32)) == 1.0


def test_the_level_of_an_empty_chunk_is_zero() -> None:
    assert level(np.zeros(0, dtype=np.float32)) == 0.0
