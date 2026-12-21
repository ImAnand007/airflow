from __future__ import annotations

import numpy as np
import pytest

from transcription.portable import features, mel

SAMPLE_RATE = 16000
FEATURES = 128
N_FFT = 512

CONFIGURATION: dict[str, object] = {
    "_target_": "nemo.collections.asr.modules.AudioToMelSpectrogramPreprocessor",
    "sample_rate": SAMPLE_RATE,
    "normalize": "per_feature",
    "window_size": 0.025,
    "window_stride": 0.01,
    "window": "hann",
    "features": FEATURES,
    "n_fft": N_FFT,
    "log": True,
    "frame_splicing": 1,
    "dither": 0.00001,
    "pad_to": 0,
    "pad_value": 0,
}


def noise(count: int, seed: int = 0) -> np.ndarray:
    generator = np.random.default_rng(seed)
    return (generator.standard_normal(count) * 0.1).astype(np.float32)


def slaney_hz_to_mel(frequency: float) -> float:
    if frequency >= 1000.0:
        return 15.0 + np.log(frequency / 1000.0) / (np.log(6.4) / 27.0)
    return frequency / (200.0 / 3.0)


def slaney_mel_to_hz(mels: float) -> float:
    if mels >= 15.0:
        return 1000.0 * np.exp((np.log(6.4) / 27.0) * (mels - 15.0))
    return (200.0 / 3.0) * mels


def reference_filterbank(sample_rate: int, n_fft: int, n_mels: int) -> np.ndarray:
    frequencies = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate)
    points = [
        slaney_mel_to_hz(mel_point)
        for mel_point in np.linspace(slaney_hz_to_mel(0.0), slaney_hz_to_mel(sample_rate / 2), n_mels + 2)
    ]
    bank = np.zeros((n_mels, frequencies.size), dtype=np.float64)
    for index in range(n_mels):
        left, center, right = points[index], points[index + 1], points[index + 2]
        rising = (frequencies - left) / (center - left)
        falling = (right - frequencies) / (right - center)
        triangle = np.clip(np.minimum(rising, falling), 0.0, 1.0)
        bank[index] = triangle * (2.0 / (right - left))
    return bank.astype(np.float32)


def test_the_mel_filterbank_has_one_row_per_band_and_one_column_per_bin() -> None:
    bank = mel.mel_filterbank(SAMPLE_RATE, N_FFT, FEATURES)

    assert bank.shape == (FEATURES, N_FFT // 2 + 1)
    assert bank.dtype == np.float32


def test_the_mel_filterbank_matches_the_slaney_triangles() -> None:
    bank = mel.mel_filterbank(SAMPLE_RATE, N_FFT, FEATURES)

    assert np.allclose(bank, reference_filterbank(SAMPLE_RATE, N_FFT, FEATURES), atol=1e-6)


def test_each_mel_band_rises_then_falls_with_its_peak_at_the_band_center() -> None:
    bank = mel.mel_filterbank(SAMPLE_RATE, N_FFT, FEATURES)
    frequencies = np.fft.rfftfreq(N_FFT, d=1.0 / SAMPLE_RATE)

    assert np.all(bank >= 0.0)
    for index, row in enumerate(bank):
        center = slaney_mel_to_hz(slaney_hz_to_mel(0.0) + (index + 1) * (slaney_hz_to_mel(SAMPLE_RATE / 2) / (FEATURES + 1)))
        assert abs(frequencies[int(np.argmax(row))] - center) <= frequencies[1]
        assert np.all(np.diff(row[: int(np.argmax(row)) + 1]) >= 0.0)
        assert np.all(np.diff(row[int(np.argmax(row)) :]) <= 0.0)


def test_the_hann_window_matches_the_half_sample_offset_formula() -> None:
    window = mel.window_of("hann", 400, N_FFT)

    assert np.allclose(window[:400], np.hanning(401)[:-1], atol=1e-6)


def test_the_window_is_zero_padded_to_the_transform_length() -> None:
    window = mel.window_of("hann", 400, N_FFT)

    assert window.shape == (N_FFT,)
    assert np.all(window[400:] == 0.0)


def test_an_unsupported_window_is_refused() -> None:
    with pytest.raises(ValueError, match="window"):
        mel.window_of("triangle", 400, N_FFT)


def test_the_magnitude_spectrogram_adds_absolute_real_and_imaginary() -> None:
    n_fft = 8
    hop = 4
    samples = np.zeros(16, dtype=np.float32)
    samples[5] = 1.0

    padded = np.pad(samples, n_fft // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, n_fft)[::hop]
    matrix = np.exp(-2j * np.pi * np.outer(np.arange(n_fft // 2 + 1), np.arange(n_fft)) / n_fft)
    direct = (matrix @ frames.T).T

    actual = mel.magnitude_spectrogram(samples, np.ones(n_fft, dtype=np.float32), mel.SpectrogramGeometry(n_fft, hop))

    assert np.allclose(actual, np.abs(direct.real) + np.abs(direct.imag), atol=1e-5)
    assert not np.allclose(actual, np.abs(direct), atol=1e-5)


def test_the_log_mel_has_one_row_per_hop_and_one_column_per_band() -> None:
    result = features.log_mel(noise(SAMPLE_RATE), CONFIGURATION)

    assert result.shape == (SAMPLE_RATE // 160 + 1, FEATURES)
    assert result.dtype == np.float32
    assert np.all(np.isfinite(result))


def test_every_mel_band_is_normalized_across_time() -> None:
    result = features.log_mel(noise(SAMPLE_RATE), CONFIGURATION)

    assert np.allclose(result.mean(axis=0), 0.0, atol=1e-4)
    assert np.allclose(result.std(axis=0), 1.0, atol=1e-3)


def test_digital_silence_becomes_all_zeros() -> None:
    result = features.log_mel(np.zeros(SAMPLE_RATE // 10, dtype=np.float32), CONFIGURATION)

    assert result.shape == (SAMPLE_RATE // 10 // 160 + 1, FEATURES)
    assert np.all(np.isfinite(result))
    assert np.all(result == 0.0)


@pytest.mark.parametrize("count", [0, 100, 160])
def test_a_clip_shorter_than_one_window_yields_no_frames(count: int) -> None:
    result = features.log_mel(np.zeros(count, dtype=np.float32), CONFIGURATION)

    assert result.shape == (0, FEATURES)


def test_a_clip_between_one_hop_and_one_window_still_produces_frames() -> None:
    result = features.log_mel(noise(300), CONFIGURATION)

    assert result.shape == (2, FEATURES)
    assert np.all(np.isfinite(result))


def test_the_same_audio_gives_the_same_log_mel() -> None:
    samples = noise(SAMPLE_RATE)

    assert np.array_equal(features.log_mel(samples, CONFIGURATION), features.log_mel(samples, CONFIGURATION))


def test_more_audio_never_gives_fewer_frames() -> None:
    fewer = features.log_mel(noise(2000), CONFIGURATION)
    more = features.log_mel(noise(20000), CONFIGURATION)

    assert more.shape[0] > fewer.shape[0]


def test_padding_extends_a_short_clip_to_the_requested_length() -> None:
    result = features.log_mel(noise(1600), {**CONFIGURATION, "pad_to": 8000})

    assert result.shape == (8000 // 160 + 1, FEATURES)


def test_padding_does_not_shorten_a_longer_clip() -> None:
    result = features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "pad_to": 8000})

    assert result.shape == (SAMPLE_RATE // 160 + 1, FEATURES)


def test_the_shipped_configuration_keys_are_accepted() -> None:
    result = features.log_mel(noise(SAMPLE_RATE), CONFIGURATION)

    assert result.shape[1] == FEATURES


def test_dither_does_not_change_the_result() -> None:
    samples = noise(SAMPLE_RATE)

    with_dither = features.log_mel(samples, {**CONFIGURATION, "dither": 0.5})
    without_dither = features.log_mel(samples, {**CONFIGURATION, "dither": 0.0})

    assert np.array_equal(with_dither, without_dither)


def test_no_preemphasis_and_zero_preemphasis_agree() -> None:
    samples = noise(SAMPLE_RATE)

    disabled = features.log_mel(samples, {**CONFIGURATION, "preemph": None})
    zeroed = features.log_mel(samples, {**CONFIGURATION, "preemph": 0.0})

    assert np.array_equal(disabled, zeroed)
    assert not np.allclose(disabled, features.log_mel(samples, CONFIGURATION))


def test_magnitude_power_changes_the_result() -> None:
    samples = noise(SAMPLE_RATE)

    linear = features.log_mel(samples, {**CONFIGURATION, "mag_power": 1.0})

    assert not np.allclose(linear, features.log_mel(samples, CONFIGURATION))


def test_all_normalization_centers_every_value() -> None:
    result = features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "normalize": "all"})

    assert abs(float(result.mean())) < 1e-4
    assert abs(float(result.std()) - 1.0) < 1e-3


def test_per_feature_and_all_normalization_differ() -> None:
    samples = noise(SAMPLE_RATE)

    per_feature = features.log_mel(samples, CONFIGURATION)
    global_values = features.log_mel(samples, {**CONFIGURATION, "normalize": "all"})

    assert not np.allclose(per_feature, global_values)


def test_a_missing_required_key_is_refused() -> None:
    configuration = {key: value for key, value in CONFIGURATION.items() if key != "n_fft"}

    with pytest.raises(ValueError, match="n_fft"):
        features.log_mel(noise(SAMPLE_RATE), configuration)


def test_a_nonpositive_required_key_is_refused() -> None:
    with pytest.raises(ValueError, match="sample_rate"):
        features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "sample_rate": 0})


def test_a_window_too_small_for_the_sample_rate_is_refused() -> None:
    with pytest.raises(ValueError, match="window_size"):
        features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "window_size": 0.00001})


def test_a_negative_pad_to_is_refused() -> None:
    with pytest.raises(ValueError, match="pad_to"):
        features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "pad_to": -1})


def test_an_unsupported_normalization_is_refused() -> None:
    with pytest.raises(ValueError, match="normalization"):
        features.log_mel(noise(SAMPLE_RATE), {**CONFIGURATION, "normalize": "per_time"})
