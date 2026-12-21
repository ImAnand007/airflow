from __future__ import annotations

import functools
from dataclasses import dataclass

import numpy as np

_F_SP = 200.0 / 3
_MIN_LOG_HZ = 1000.0
_MIN_LOG_MEL = _MIN_LOG_HZ / _F_SP
_LOG_STEP = np.log(6.4) / 27.0


@dataclass(frozen=True)
class SpectrogramGeometry:
    n_fft: int
    hop_length: int


def _hz_to_mel(frequency: float) -> float:
    if frequency >= _MIN_LOG_HZ:
        return _MIN_LOG_MEL + np.log(frequency / _MIN_LOG_HZ) / _LOG_STEP
    return frequency / _F_SP


def _mel_to_hz(mels: np.ndarray) -> np.ndarray:
    hertz = _F_SP * mels
    logarithmic = mels >= _MIN_LOG_MEL
    hertz[logarithmic] = _MIN_LOG_HZ * np.exp(_LOG_STEP * (mels[logarithmic] - _MIN_LOG_MEL))
    return hertz


@functools.lru_cache(maxsize=None)
def mel_filterbank(sample_rate: int, n_fft: int, n_mels: int) -> np.ndarray:
    """The Slaney mel filter bank, one row per band and one column per FFT bin."""
    fft_frequencies = np.fft.rfftfreq(int(n_fft), d=1.0 / sample_rate)
    edges = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(sample_rate / 2), int(n_mels) + 2))
    widths = np.diff(edges)
    ramps = np.subtract.outer(edges, fft_frequencies)
    rising = -ramps[:-2] / widths[:-1, None]
    falling = ramps[2:] / widths[1:, None]
    weights = np.maximum(0, np.minimum(rising, falling)).astype(np.float32)
    weights *= (2.0 / (edges[2:] - edges[:-2]))[:, None]
    return weights


def window_of(name: str, win_length: int, n_fft: int) -> np.ndarray:
    """The analysis window of `win_length`, truncated or zero-padded to `n_fft`."""
    window = _base_window(name, win_length)
    if window.size == n_fft:
        return window
    if window.size > n_fft:
        return window[:n_fft]
    return np.pad(window, (0, n_fft - window.size))


def magnitude_spectrogram(samples: np.ndarray, window: np.ndarray, geometry: SpectrogramGeometry) -> np.ndarray:
    """The short-time spectrum of a mono signal, one row per hop, as absolute real plus imaginary."""
    padded = _reflect_pad(samples, geometry.n_fft // 2)
    if padded.size < geometry.n_fft:
        return np.zeros((0, geometry.n_fft // 2 + 1), dtype=np.float32)

    frames = np.lib.stride_tricks.sliding_window_view(padded, geometry.n_fft)[:: geometry.hop_length]
    spectrum = np.fft.rfft(frames * window, axis=1)
    return (np.abs(spectrum.real) + np.abs(spectrum.imag)).astype(np.float32)


def _base_window(name: str, length: int) -> np.ndarray:
    if name in ("hann", "hanning"):
        return np.hanning(length + 1)[:-1].astype(np.float32)
    if name == "hamming":
        return np.hamming(length + 1)[:-1].astype(np.float32)
    if name == "blackman":
        return np.blackman(length + 1)[:-1].astype(np.float32)
    if name == "bartlett":
        return np.bartlett(length + 1)[:-1].astype(np.float32)
    raise ValueError(f"unsupported analysis window {name!r}")


def _reflect_pad(samples: np.ndarray, padding: int) -> np.ndarray:
    if padding <= 0:
        return samples
    prefix = samples[1 : padding + 1][::-1]
    suffix = samples[-(padding + 1) : -1][::-1]
    return np.concatenate([prefix, samples, suffix])
