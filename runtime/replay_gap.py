from __future__ import annotations

import numpy as np

from .audio import CHUNK, Endpointer


class ReplayGap:
    def __init__(self, is_hold: bool, endpointer: Endpointer | None = None) -> None:
        """Track the safe boundary needed before replay resumes after a discarded gap."""
        self._is_hold = is_hold
        self._endpointer = endpointer or Endpointer()
        self._quiet_samples = 0
        self._required_quiet_samples = self._endpointer.silence_chunks * CHUNK

    def is_safe_boundary(self, chunk: object, is_key_open: bool | None) -> bool:
        """Whether this chunk closes the gap safely and must be discarded with it."""
        if self._is_hold:
            return is_key_open is False

        quiet_sample_count = self._count_quiet_samples(chunk)
        if quiet_sample_count is None:
            self._quiet_samples = 0
            return False

        self._quiet_samples += quiet_sample_count
        return self._quiet_samples >= self._required_quiet_samples

    def _count_quiet_samples(self, chunk: object) -> int | None:
        samples = _as_mono_waveform(chunk)
        if samples is None:
            return None

        root_mean_square = float(np.sqrt(np.mean(np.square(samples))))
        threshold = max(self._endpointer.floor, self._endpointer.noise * self._endpointer.ratio)
        if root_mean_square > threshold:
            return None

        return int(samples.size)


def _as_mono_waveform(chunk: object) -> np.ndarray | None:
    try:
        samples = np.asarray(chunk, dtype=np.float32)
    except (TypeError, ValueError):
        return None

    if samples.ndim != 1 or not samples.size or not bool(np.all(np.isfinite(samples))):
        return None

    return samples
