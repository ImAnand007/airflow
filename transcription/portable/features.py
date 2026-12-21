from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import mel

_LOG_FLOOR = 1e-5
_NORMALIZATION_FLOOR = 1e-5
_DEFAULT_PREEMPHASIS = 0.97
_DEFAULT_MAGNITUDE_POWER = 2.0
_SUPPORTED_NORMALIZATIONS = ("per_feature", "all")


@dataclass(frozen=True)
class MelConfiguration:
    sample_rate: int
    features: int
    n_fft: int
    window_size: float
    window_stride: float
    window: str
    normalize: str
    pad_to: int
    pad_value: float
    preemphasis: float | None
    magnitude_power: float

    @property
    def win_length(self) -> int:
        """The analysis window length in samples."""
        return int(self.window_size * self.sample_rate)

    @property
    def hop_length(self) -> int:
        """The distance between consecutive frames in samples."""
        return int(self.window_stride * self.sample_rate)


def parse_configuration(configuration: dict[str, object]) -> MelConfiguration:
    """Read the raw `preprocessor` section of a model config into typed mel settings."""
    normalize = str(configuration.get("normalize", "per_feature"))
    if normalize not in _SUPPORTED_NORMALIZATIONS:
        raise ValueError(f"unsupported normalization {normalize!r}")

    preemphasis = configuration.get("preemph", _DEFAULT_PREEMPHASIS)
    settings = MelConfiguration(
        sample_rate=_positive_int(configuration, "sample_rate"),
        features=_positive_int(configuration, "features"),
        n_fft=_positive_int(configuration, "n_fft"),
        window_size=_positive_float(configuration, "window_size"),
        window_stride=_positive_float(configuration, "window_stride"),
        window=str(configuration.get("window", "hann")),
        normalize=normalize,
        pad_to=_non_negative_int(configuration, "pad_to"),
        pad_value=float(configuration.get("pad_value", 0.0)),
        preemphasis=None if preemphasis is None else float(preemphasis),
        magnitude_power=float(configuration.get("mag_power", _DEFAULT_MAGNITUDE_POWER)),
    )

    if settings.win_length <= 0 or settings.hop_length <= 0:
        raise ValueError("window_size and window_stride are too small for the sample rate")
    return settings


def log_mel(audio: np.ndarray, configuration: dict[str, object]) -> np.ndarray:
    """The normalized log mel spectrogram of a mono signal, shaped [time, mel] in float32.

    Args:
        audio: the mono samples.
        configuration: the raw `preprocessor` section of the model config.

    Returns:
        One row per hop and one column per mel band, or an empty array when the clip is too short.
    """
    settings = parse_configuration(configuration)
    samples = _prepare_audio(audio, settings)
    if samples.size == 0:
        return np.zeros((0, settings.features), dtype=np.float32)

    geometry = mel.SpectrogramGeometry(settings.n_fft, settings.hop_length)
    window = mel.window_of(settings.window, settings.win_length, settings.n_fft)
    spectrogram = mel.magnitude_spectrogram(samples, window, geometry)
    if spectrogram.shape[0] == 0:
        return np.zeros((0, settings.features), dtype=np.float32)

    filterbank = mel.mel_filterbank(settings.sample_rate, settings.n_fft, settings.features)
    values = np.log(filterbank @ (spectrogram ** settings.magnitude_power).T + _LOG_FLOOR)
    return _normalize(values, settings.normalize).T.astype(np.float32)


def _prepare_audio(audio: np.ndarray, settings: MelConfiguration) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if 0 < settings.pad_to and samples.size < settings.pad_to:
        samples = np.pad(samples, (0, settings.pad_to - samples.size), constant_values=settings.pad_value)
    if settings.preemphasis is None or samples.size == 0:
        return samples

    emphasized = np.empty_like(samples)
    emphasized[0] = samples[0]
    emphasized[1:] = samples[1:] - settings.preemphasis * samples[:-1]
    return emphasized


def _normalize(values: np.ndarray, normalize: str) -> np.ndarray:
    if normalize == "per_feature":
        mean = values.mean(axis=1, keepdims=True)
        std = values.std(axis=1, keepdims=True)
    else:
        mean = values.mean()
        std = values.std()
    return (values - mean) / (std + _NORMALIZATION_FLOOR)


def _positive_int(configuration: dict[str, object], key: str) -> int:
    value = int(_required(configuration, key))
    if value <= 0:
        raise ValueError(f"{key} must be positive")
    return value


def _non_negative_int(configuration: dict[str, object], key: str) -> int:
    value = int(configuration.get(key, 0))
    if value < 0:
        raise ValueError(f"{key} must not be negative")
    return value


def _positive_float(configuration: dict[str, object], key: str) -> float:
    value = float(_required(configuration, key))
    if value <= 0:
        raise ValueError(f"{key} must be positive")
    return value


def _required(configuration: dict[str, object], key: str) -> object:
    if key not in configuration:
        raise ValueError(f"missing preprocessor key {key!r}")
    return configuration[key]
