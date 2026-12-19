from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np


class InputStream(Protocol):
    @property
    def active(self) -> bool: ...

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class MicrophoneAccess(Protocol):
    def is_denied(self) -> bool:
        """Whether microphone access is denied."""


@dataclass(frozen=True)
class InputRequest:
    sample_rate: int
    block_size: int
    device: object | None = None


class MicrophoneBridge(Protocol):
    def open_input(self, capture: Callable[[np.ndarray], None], request: InputRequest) -> InputStream:
        """Open an input stream without starting capture."""


_microphone_access: MicrophoneAccess | None = None


def use_microphone_access(microphone_access: MicrophoneAccess) -> None:
    """Install a one-way microphone access gate; once installed it cannot be replaced."""
    global _microphone_access
    if _microphone_access is None:
        _microphone_access = microphone_access


def is_microphone_access_denied() -> bool:
    """Whether the installed microphone access gate denies capture."""
    return _microphone_access is not None and _microphone_access.is_denied()


def _open_default_stream(capture: Callable[[np.ndarray], None], request: InputRequest) -> InputStream:
    import sounddevice as sd

    def deliver(samples: np.ndarray, frames: int, time_info: object, status: object) -> None:
        capture(samples[:, 0].copy())

    return sd.InputStream(
        samplerate=request.sample_rate,
        channels=1,
        dtype="float32",
        blocksize=request.block_size,
        device=request.device,
        callback=deliver,
    )


def open_input(capture: Callable[[np.ndarray], None], request: InputRequest,
               bridge: MicrophoneBridge | None = None) -> InputStream:
    """Open an input stream without starting capture; denied access never falls back."""
    if is_microphone_access_denied():
        raise PermissionError("microphone access is denied")

    if bridge is not None:
        return bridge.open_input(capture, request)

    return _open_default_stream(capture, request)
