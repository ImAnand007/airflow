from __future__ import annotations

import numpy as np

PCM16_SCALE = 32767.0


def resample(samples: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    """Mono samples at another rate, by linear interpolation.

    Args:
        samples: Mono samples as float32.
        source_rate: The rate the samples were captured at.
        target_rate: The rate they are wanted at.

    Returns:
        The samples at the target rate; an empty chunk stays empty.

    Raises:
        ValueError: When a rate is not positive.
    """
    source = np.asarray(samples, dtype=np.float32).reshape(-1)
    if source.size == 0 or source_rate == target_rate:
        return source
    if source_rate <= 0 or target_rate <= 0:
        raise ValueError("a sample rate must be positive")

    count = max(1, int(round(source.size * target_rate / source_rate)))
    positions = np.arange(count, dtype=np.float64) * (source_rate / target_rate)

    return np.interp(positions, np.arange(source.size), source).astype(np.float32)


def pcm16(samples: np.ndarray) -> bytes:
    """Float samples in -1..1 as 16-bit mono PCM, clipped at the ends of the range."""
    values = np.clip(np.asarray(samples, dtype=np.float32).reshape(-1), -1.0, 1.0) * PCM16_SCALE

    return np.rint(values).astype(np.int16).tobytes()


def to_pcm16(samples: np.ndarray, source_rate: int, target_rate: int) -> bytes:
    """Microphone samples as 16-bit mono PCM at the rate a backend reads."""
    return pcm16(resample(samples, source_rate, target_rate))


def samples_of_pcm16(pcm16_bytes: bytes) -> np.ndarray:
    """16-bit mono PCM as float samples in -1..1."""
    return np.frombuffer(pcm16_bytes, dtype=np.int16).astype(np.float32) / PCM16_SCALE


def level(samples: np.ndarray) -> float:
    """How loud mono samples are, as a root mean square from 0 to 1."""
    values = np.asarray(samples, dtype=np.float32).reshape(-1)
    if values.size == 0:
        return 0.0

    return float(np.sqrt(np.mean(np.square(values))))
