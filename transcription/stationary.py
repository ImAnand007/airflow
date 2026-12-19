from __future__ import annotations

import numpy as np

from .base import SR

MINIMUM_DURATION_SECONDS = 0.24
MAXIMUM_ANALYSIS_SECONDS = 20.0
WINDOW_SAMPLES = SR * 30 // 1000
WINDOW_WEIGHTS = np.hanning(WINDOW_SAMPLES)
MAXIMUM_LOCAL_CORRELATION = 0.17
MINIMUM_SAMPLE_COUNT = int(SR * MINIMUM_DURATION_SECONDS)
MAXIMUM_SAMPLE_COUNT = int(SR * MAXIMUM_ANALYSIS_SECONDS)
FREQUENCY_BAND_COUNT = 32
FREQUENCY_BAND_WIDTH_BINS = 7
MINIMUM_SINE = 0.2
STRIDE_LIMIT = 256
MINIMUM_RECURRENCE_MARGIN = 1e-9
RESIDUAL_LIMIT = 0.02
AMPLITUDE_LIMIT = 0.03
MAXIMUM_WINDOW_RMS_COEFFICIENT = 0.07
MINIMUM_SPECTRAL_FLATNESS = 0.90
MINIMUM_FRAME_SPECTRAL_FLATNESS = 0.60
PITCH_BAND_START_BIN = 1
PITCH_BAND_END_BIN = 65
STRONG_PITCH_POWER_RATIO = 14.0
LOW_BAND_START = 2
LOW_BAND_END = 45
DENSE_BIN_COUNT = 8
LOW_BAND_SHARE_LIMIT = 0.36
DENSE_SHARE_LIMIT = 0.195
PITCH_PERSISTENCE_WINDOWS = (2, 4, 8)
PITCH_PERSISTENCE_LIMITS = (8.5, 5.5, 3.5)


def is_stationary_noise(audio: np.ndarray) -> bool:
    """Check for sustained broadband noise or a steady pure tone.

    Args:
        audio: Mono 16 kHz float audio.

    Returns:
        True when the signal passes the stationary noise checks.
    """
    samples = np.asarray(audio)

    if samples.ndim != 1 or samples.size < MINIMUM_SAMPLE_COUNT:
        return False

    if samples.size > MAXIMUM_SAMPLE_COUNT or not np.all(np.isfinite(samples)):
        return False

    samples = _remove_digital_padding(samples)
    if samples.size < MINIMUM_SAMPLE_COUNT or np.ptp(samples) == 0.0:
        return False

    samples = samples.astype(np.float64, copy=False)
    centered = samples - np.mean(samples)
    windows = np.lib.stride_tricks.sliding_window_view(centered, WINDOW_SAMPLES)
    starts = np.linspace(0, len(windows) - 1, 1 + samples.size * 2 // WINDOW_SAMPLES, dtype=int)
    frames = windows[starts]

    if not _has_stable_energy(frames):
        return False

    spectrum = np.fft.rfft(frames * WINDOW_WEIGHTS, axis=1)
    frame_power = np.abs(spectrum[:, 1:WINDOW_SAMPLES // 2]) ** 2
    average_power = np.mean(frame_power, axis=0)

    if _is_flat_noise(frame_power, average_power):
        if not _has_uncorrelated_frames(frames) or _has_low_band_structure(frame_power):
            return False
        return not _has_pitched_section(frame_power / np.mean(frame_power, axis=1, keepdims=True))

    return _is_pure_tone(centered)


def _has_uncorrelated_frames(frames: np.ndarray) -> bool:
    energy = np.sum(frames * frames, axis=1)
    adjacent = np.sum(frames[:, 1:] * frames[:, :-1], axis=1)
    return bool(np.all(np.abs(adjacent) < MAXIMUM_LOCAL_CORRELATION * energy))


def _has_stable_energy(frames: np.ndarray) -> bool:
    frame_rms = np.sqrt(np.mean(frames * frames, axis=1))
    mean_rms = float(np.mean(frame_rms))

    if mean_rms <= 0.0:
        return False

    coefficient = float(np.std(frame_rms) / mean_rms)
    return coefficient <= MAXIMUM_WINDOW_RMS_COEFFICIENT


def _band_flatness(band_power: np.ndarray) -> float:
    floored = np.maximum(band_power, np.finfo(np.float64).tiny)
    geometric_mean = np.exp(np.mean(np.log(floored)))
    return float(geometric_mean / np.mean(floored))


def _is_flat_noise(frame_power: np.ndarray, average_power: np.ndarray) -> bool:
    used_bins = FREQUENCY_BAND_COUNT * FREQUENCY_BAND_WIDTH_BINS
    average_bands = average_power[:used_bins].reshape(
        FREQUENCY_BAND_COUNT,
        FREQUENCY_BAND_WIDTH_BINS,
    ).mean(axis=1)

    if _band_flatness(average_bands) < MINIMUM_SPECTRAL_FLATNESS:
        return False

    frame_bands = frame_power[:, :used_bins].reshape(
        frame_power.shape[0],
        FREQUENCY_BAND_COUNT,
        FREQUENCY_BAND_WIDTH_BINS,
    ).mean(axis=2)
    floored = np.maximum(frame_bands, np.finfo(np.float64).tiny)
    geometric_mean = np.exp(np.mean(np.log(floored), axis=1))
    return bool(np.all(geometric_mean >= MINIMUM_FRAME_SPECTRAL_FLATNESS * np.mean(floored, axis=1)))


def _is_pure_tone(signal: np.ndarray) -> bool:
    fit = _fit_tone_recurrence(signal)
    if fit is None:
        return False

    angular_frequency, offset = fit
    tone = signal - offset
    stride = _choose_stride(angular_frequency)
    return _has_small_residual(tone, angular_frequency, stride) and _has_steady_amplitude(
        tone, angular_frequency, stride
    )


def _fit_tone_recurrence(signal: np.ndarray) -> tuple[float, float] | None:
    """Fit the two-step tone recurrence by centered least squares.

    Returns:
        Angular frequency and constant offset, or None when the fit is ill-conditioned.
    """
    middle = signal[1:-1]
    neighbor_average = (signal[2:] + signal[:-2]) / 2.0
    middle_mean = float(np.mean(middle))
    average_mean = float(np.mean(neighbor_average))
    centered_middle = middle - middle_mean
    variance = float(np.dot(centered_middle, centered_middle))

    if variance <= 0.0:
        return None

    # The centered middle sums to zero, so the neighbor average mean cancels out.
    covariance = float(np.dot(centered_middle, neighbor_average))
    slope = covariance / variance

    if not -1.0 + MINIMUM_RECURRENCE_MARGIN < slope < 1.0 - MINIMUM_RECURRENCE_MARGIN:
        return None

    intercept = average_mean - slope * middle_mean
    offset = intercept / (1.0 - slope)
    return float(np.arccos(slope)), offset


def _choose_stride(angular_frequency: float) -> int:
    strides = np.arange(1, STRIDE_LIMIT + 1)
    scores = strides * np.abs(np.sin(strides * angular_frequency))
    return int(strides[np.argmax(scores)])


def _has_small_residual(signal: np.ndarray, angular_frequency: float, stride: int) -> bool:
    # A sinusoid obeys the same two-step recurrence at any fixed sample spacing.
    coefficient = 2.0 * np.cos(angular_frequency * stride)
    residual = signal[2 * stride:] + signal[:-2 * stride] - coefficient * signal[stride:-stride]
    root_mean_square = float(np.sqrt(np.mean(residual * residual)))
    return root_mean_square <= RESIDUAL_LIMIT * float(np.max(np.abs(signal)))


def _has_steady_amplitude(signal: np.ndarray, angular_frequency: float, stride: int) -> bool:
    phase = angular_frequency * stride
    sine = float(np.sin(phase))
    if abs(sine) < MINIMUM_SINE:
        return False
    head = signal[:-stride]
    quadrature = (signal[stride:] - np.cos(phase) * head) / sine
    power = head * head + quadrature * quadrature
    mean = float(np.mean(power))
    return mean > 0.0 and float(np.std(power)) <= AMPLITUDE_LIMIT * mean


def _remove_digital_padding(samples: np.ndarray) -> np.ndarray:
    """Return a view of the mono samples without exact zero prefix or suffix."""
    if samples[0] and samples[-1]:
        return samples

    nonzero = samples != 0
    if not nonzero.any():
        return samples[:0]
    start = int(nonzero.argmax())
    end = samples.size - int(nonzero[::-1].argmax())
    return samples[start:end]


def _has_low_band_structure(frame_power: np.ndarray) -> bool:
    # The first non-DC bin is at index zero. The slice covers 100 to 1500 Hz.
    low_band = frame_power[:, LOW_BAND_START:LOW_BAND_END]
    totals = frame_power.sum(axis=1)
    if np.any(low_band.sum(axis=1) > LOW_BAND_SHARE_LIMIT * totals):
        return True

    strongest = np.partition(low_band, -DENSE_BIN_COUNT, axis=1)[:, -DENSE_BIN_COUNT:]
    return bool(np.any(strongest.sum(axis=1) > DENSE_SHARE_LIMIT * totals))


def _has_pitched_section(normalized: np.ndarray) -> bool:
    pitch_power = normalized[:, PITCH_BAND_START_BIN:PITCH_BAND_END_BIN]
    if np.max(pitch_power) >= STRONG_PITCH_POWER_RATIO:
        return True

    prefix = np.vstack((np.zeros((1, pitch_power.shape[1])), np.cumsum(pitch_power, axis=0)))
    for window, limit in zip(PITCH_PERSISTENCE_WINDOWS, PITCH_PERSISTENCE_LIMITS, strict=True):
        if pitch_power.shape[0] < window:
            continue
        if np.max(prefix[window:] - prefix[:-window]) / window >= limit:
            return True

    return False
