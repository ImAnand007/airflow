from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

import numpy as np

from .audio import CHUNK, SR, CapturedChunk
from .holdstate import HoldPress
from .host import devices

OWNERSHIP_ATTRIBUTE = "captured_ownership"
PRESS_ATTRIBUTE = "captured_press"
RELEASE_GRACE_SECONDS = 0.25


class InputStream(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


class KeyToTalk(Protocol):
    @property
    def open(self) -> bool: ...

    def on_press(self, callback: Callable[[], None]) -> None: ...


def default_input(capture: Callable[[np.ndarray], None]) -> InputStream:
    """Open the default input device without starting it, so nothing is captured yet."""
    request = devices.InputRequest(sample_rate=SR, block_size=CHUNK)
    return devices.open_input(capture, request)


def stream_is_active(stream: object, on_failure: Callable[[Exception | None], object]) -> bool:
    """Whether the stream still reports active, reporting a probe error as a failure."""
    try:
        if bool(getattr(stream, "active", True)):
            return True
        on_failure(None)
        return False
    except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
        on_failure(error)
        return False


def mark_ownership(chunk: CapturedChunk, epoch: int, is_held: bool,
                   press: HoldPress | None = None) -> CapturedChunk:
    """Tag a chunk with the press epoch, held state and press cancellation state it belongs to."""
    setattr(chunk, OWNERSHIP_ATTRIBUTE, (epoch, is_held))
    setattr(chunk, PRESS_ATTRIBUTE, press)
    return chunk


def capture_ownership(chunk: object) -> tuple[int, bool] | None:
    """The epoch and held state recorded when a chunk was captured, or None when unknown."""
    return getattr(chunk, OWNERSHIP_ATTRIBUTE, None)


def capture_press(chunk: object) -> HoldPress | None:
    """The press cancellation state recorded when a chunk was captured, or None when unknown."""
    return getattr(chunk, PRESS_ATTRIBUTE, None)


def release_grace(deadline: tuple[int, float] | None, epoch: int,
                  is_released: bool) -> tuple[tuple[int, float] | None, float]:
    """The release grace deadline for this press epoch and the time left before it stops."""
    if is_released:
        return None, 0.0
    now = time.monotonic()
    if deadline is None or deadline[0] != epoch:
        deadline = (epoch, now + RELEASE_GRACE_SECONDS)
    return deadline, deadline[1] - now
