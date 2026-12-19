from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from types import TracebackType

import numpy as np

from .audio import CHUNK, SR, CapturedChunk, MicrophoneUnavailable, stamped
from .holdcapture import (
    RELEASE_GRACE_SECONDS, InputStream, KeyToTalk, capture_ownership, capture_press,
    default_input, mark_ownership, release_grace, stream_is_active,
)
from .holdstate import HoldPress

CHUNK_SECONDS = CHUNK / SR
STALLED_AFTER_SECONDS = 1.0
SWITCH_JOIN_SECONDS = 2.0
LOSS_CHECK_SECONDS = 0.05
MICROPHONE_ERROR_MESSAGE = "the microphone is unavailable"

__all__ = ["HeldMic", "MicrophoneUnavailable", "InputStream", "KeyToTalk", "default_input",
           "mark_ownership", "capture_ownership", "capture_press", "RELEASE_GRACE_SECONDS"]


class HeldMic:
    def __init__(self, key: KeyToTalk,
                 open_input: Callable[[Callable[[np.ndarray], None]], InputStream] = default_input,
                 clock: Callable[[], float] = time.monotonic):
        self._key = key
        self._clock = clock
        self._heard: queue.Queue[CapturedChunk | None] = queue.Queue()
        self._changed = threading.Event()
        self._capturing = threading.Event()
        self._announced = threading.Event()
        self._lock = threading.Lock()
        self._ownership: tuple[int, HoldPress | None] = (0, None)
        self._release_epoch: int | None = None
        self._wake_pending = False
        self._closed = False
        self._failure: MicrophoneUnavailable | None = None
        self._needs_stop = False
        try:
            self._stream = open_input(self._capture)
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            raise MicrophoneUnavailable(MICROPHONE_ERROR_MESSAGE) from error
        self._switch = threading.Thread(target=self._follow_the_key, name="microphone", daemon=True)

    def __enter__(self) -> HeldMic:
        try:
            self._key.on_press(self._pressed)
            register_release = getattr(self._key, "on_release", None)
            if callable(register_release):
                register_release(self._changed.set)
            if self._key.open:
                self._pressed()
            self._switch.start()
        except Exception as error:  # noqa: BLE001  registration failures close the stream and hide raw details
            failure = self._mark_failure(error)
            with suppress(Exception):  # noqa: BLE001  the registration failure stays the stable error
                self._stream.close()
            raise failure
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_value: BaseException | None,
                 traceback: TracebackType | None) -> None:
        with self._lock:
            self._closed = True
            self._capturing.clear()
            failure_before_cleanup = self._failure
        self._changed.set()
        self._switch.join(SWITCH_JOIN_SECONDS)
        self._stop_device()
        try:
            self._stream.close()
        except Exception as error:  # noqa: BLE001  cleanup reports a stable microphone failure
            self._mark_failure(error)
        self._announce_failure()
        if exc_type is None and self._failure is not None and self._failure is not failure_before_cleanup:
            raise self._failure

    def __iter__(self) -> Iterator[CapturedChunk]:
        while True:
            yield self._next()

    def _next(self) -> CapturedChunk:
        self._raise_if_unavailable()
        patience = STALLED_AFTER_SECONDS if self._capturing.is_set() else CHUNK_SECONDS
        try:
            heard = self._heard.get(timeout=patience)
        except queue.Empty:
            heard = None
        self._raise_if_unavailable()
        if heard is not None:
            return heard
        epoch, press = self._ownership
        silence = stamped(np.zeros(CHUNK, dtype=np.float32), self._clock())
        return mark_ownership(silence, epoch, self._key.open, press)

    def _pressed(self) -> None:
        """Runs on the key watcher's thread, so it only leaves word and returns."""
        if self._closed:
            return
        self._mark_lost()

        press = getattr(self._key, "current_press", None)
        press = press if isinstance(press, HoldPress) else None

        with self._lock:
            if self._closed or self._failure is not None:
                return
            epoch, _ = self._ownership
            self._ownership = (epoch + 1, press)
            self._release_epoch = None
            if not self._capturing.is_set():
                self._capturing.set()
                self._wake_pending = True

        self._changed.set()

    def _capture(self, samples: np.ndarray) -> None:
        with self._lock:
            if self._closed or self._failure is not None or not self._capturing.is_set():
                return
            epoch = self._ownership[0]

        if self._mark_lost():
            return

        is_held = self._key.open

        if self._mark_lost():
            return

        with self._lock:
            if self._closed or self._failure is not None or not self._capturing.is_set():
                return
            current_epoch, press = self._ownership
            if current_epoch != epoch:
                return
            chunk = mark_ownership(stamped(samples.copy(), self._clock()), epoch, is_held, press)
            self._heard.put(chunk)
            if not is_held:
                self._release_epoch = epoch

        if self._mark_lost():
            return

        if not is_held:
            self._changed.set()

    def _follow_the_key(self) -> None:
        try:
            self._switch_loop()
        except Exception as error:  # noqa: BLE001  a switch failure reaches the consumer as a stable error
            self._mark_failure(error)
        finally:
            self._stop_device()
            self._announce_failure()

    def _switch_loop(self) -> None:
        started = False
        deadline: tuple[int, float] | None = None
        self._wait_for_change(None)
        while not self._closed:
            if self._has_failed():
                return
            if started and not stream_is_active(self._stream, self._mark_failure):
                return
            if self._key.open:
                deadline = None
                with self._lock:
                    if self._closed or self._failure is not None:
                        return
                    self._release_epoch = None
                    self._capturing.set()
                if not started:
                    started = self._start_device()
                    if not started:
                        return
                with self._lock:
                    if self._wake_pending:
                        self._wake_pending = False
                        self._heard.put(None)
                self._wait_for_change(LOSS_CHECK_SECONDS)
                continue
            if started:
                deadline, remaining = self._release_wait(deadline)
                if remaining > 0:
                    self._wait_for_change(min(LOSS_CHECK_SECONDS, remaining))
                    continue
            deadline = None
            if started:
                self._stop_device()
                started = False
                if self._has_failed():
                    return
            with self._lock:
                self._capturing.clear()
                self._wake_pending = False
                self._heard.put(None)
            self._wait_for_change(None)

    def _release_wait(self, deadline: tuple[int, float] | None) -> tuple[tuple[int, float] | None, float]:
        with self._lock:
            epoch, _ = self._ownership
            is_released = self._release_epoch == epoch
        return release_grace(deadline, epoch, is_released)

    def _wait_for_change(self, timeout_in_seconds: float | None) -> None:
        self._changed.wait(timeout_in_seconds)
        self._changed.clear()

    def _mark_lost(self) -> bool:
        if not getattr(self._key, "lost", False):
            return False
        self._mark_failure()
        return True

    def _has_failed(self) -> bool:
        self._mark_lost()
        with self._lock:
            return self._failure is not None

    def _mark_failure(self, error: BaseException | None = None) -> MicrophoneUnavailable:
        with self._lock:
            if self._failure is None:
                self._failure = MicrophoneUnavailable(MICROPHONE_ERROR_MESSAGE)
                self._failure.__cause__ = error
            self._capturing.clear()
            self._wake_pending = False
            self._drain_heard()
        self._changed.set()
        return self._failure

    def _announce_failure(self) -> None:
        with self._lock:
            if self._failure is None or self._announced.is_set():
                return
            self._drain_heard()
            self._heard.put(None)
            self._announced.set()

    def _raise_if_unavailable(self) -> None:
        self._mark_lost()
        with self._lock:
            failure = self._failure
        if failure is None:
            return
        if not self._announced.is_set():
            if self._switch.is_alive():
                self._announced.wait(SWITCH_JOIN_SECONDS)
            else:
                self._stop_device()
                self._announce_failure()
        raise failure

    def _drain_heard(self) -> None:
        while True:
            try:
                self._heard.get_nowait()
            except queue.Empty:
                return

    def _start_device(self) -> bool:
        self._mark_lost()

        with self._lock:
            if self._closed or self._failure is not None:
                return False
            if self._needs_stop:
                return True
            self._needs_stop = True

        try:
            self._stream.start()
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            self._mark_failure(error)
            return False

        if not stream_is_active(self._stream, self._mark_failure):
            return False

        with self._lock:
            return not self._closed and self._failure is None

    def _stop_device(self) -> None:
        with self._lock:
            if not self._needs_stop:
                return
            self._needs_stop = False
        try:
            self._stream.stop()
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            self._mark_failure(error)
