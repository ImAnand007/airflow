from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Iterator
from typing import Protocol

import numpy as np

from .audio import CHUNK, SR, CapturedChunk, stamped
from .holdstate import HoldPress

CHUNK_SECONDS = CHUNK / SR
STALLED_AFTER_SECONDS = 1.0
SWITCH_JOIN_SECONDS = 2.0
OWNERSHIP_ATTRIBUTE = "captured_ownership"
PRESS_ATTRIBUTE = "captured_press"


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
    import sounddevice as sd

    return sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=CHUNK,
                          callback=lambda data, frames, at, status: capture(data[:, 0].copy()))


class HeldMic:
    """The microphone, capturing only while the key to talk is down.

    The device is opened once and started when the key goes down, so the system shows its
    microphone light only then. Between holds the listener is given silence at the microphone's
    pace: it keeps turning, and sees the key and a stop. The chunk the key was let go in is still
    captured, as it was when the microphone never closed.
    """

    def __init__(self, key: KeyToTalk, open_input: Callable[[Callable[[np.ndarray], None]], InputStream] = default_input,
                 clock: Callable[[], float] = time.monotonic):
        self._key = key
        self._clock = clock
        self._heard: queue.Queue[CapturedChunk | None] = queue.Queue()
        self._changed = threading.Event()
        self._capturing = threading.Event()
        self._ownership: tuple[int, HoldPress | None] = (0, None)
        self._was_let_go = False
        self._closed = False
        self._stream = open_input(self._capture)
        self._switch = threading.Thread(target=self._follow_the_key, name="microphone", daemon=True)

    def __enter__(self) -> HeldMic:
        self._key.on_press(self._pressed)
        self._switch.start()
        if self._key.open:
            self._pressed()
        return self

    def __exit__(self, *exc: object) -> None:
        self._closed = True
        self._changed.set()
        self._switch.join(SWITCH_JOIN_SECONDS)
        self._stream.close()

    def __iter__(self) -> Iterator[CapturedChunk]:
        while True:
            yield self._next()

    def _next(self) -> CapturedChunk:
        patience = STALLED_AFTER_SECONDS if self._capturing.is_set() else CHUNK_SECONDS
        try:
            heard = self._heard.get(timeout=patience)
        except queue.Empty:
            heard = None

        if heard is not None:
            return heard
        epoch, press = self._ownership
        silence = stamped(np.zeros(CHUNK, dtype=np.float32), self._clock())
        return mark_ownership(silence, epoch, self._key.open, press)

    def _pressed(self) -> None:
        """Runs on the key watcher's thread, so it only leaves word and returns."""
        epoch, _ = self._ownership
        press = getattr(self._key, "current_press", None)
        self._ownership = (epoch + 1, press if isinstance(press, HoldPress) else None)
        if not self._capturing.is_set():
            self._capturing.set()
            self._heard.put(None)
        self._changed.set()

    def _capture(self, samples: np.ndarray) -> None:
        epoch, press = self._ownership
        is_held = self._key.open
        chunk = mark_ownership(stamped(samples, self._clock()), epoch, is_held, press)
        self._heard.put(chunk)
        if not is_held:
            self._was_let_go = True
            self._changed.set()

    def _follow_the_key(self) -> None:
        started = False
        while True:
            self._changed.wait()
            self._changed.clear()
            if self._closed:
                break
            started = self._settle(started)

        if started:
            self._stream.stop()

    def _settle(self, started: bool) -> bool:
        """Start or stop the device to match the key. Returns whether it is started now."""
        if self._key.open:
            self._was_let_go = False
            self._capturing.set()
            if not started:
                self._stream.start()
            return True

        if started and not self._was_let_go:
            return True

        if started:
            self._stream.stop()
        self._capturing.clear()
        self._heard.put(None)
        return False
