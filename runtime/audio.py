"""Audio in: the microphone or a file as 16 kHz mono float32 chunks, and a simple energy endpointer.
Audio never leaves this process."""
from __future__ import annotations

import queue
import time
from collections.abc import Callable, Iterator
from typing import Protocol

import numpy as np

from .host import devices

SR = 16000
CHUNK = 1280           # 80 ms
MICROPHONE_TIMEOUT_IN_SECONDS = 1.0
STREAM_CHECK_INTERVAL_IN_SECONDS = 0.1
MAX_QUEUED_CHUNKS = 250  # 20 s: enough for a slow model cycle, not a stalled consumer
MICROPHONE_ERROR_MESSAGE = "the microphone stopped delivering audio. Check the input device and start listening again"


class CapturedChunk(np.ndarray):
    captured_at_in_seconds: float | None = None


def stamped(samples: np.ndarray, captured_at_in_seconds: float) -> CapturedChunk:
    """The samples marked with when their last one was captured, on the monotonic clock (the
    pointer's): a chunk can wait in a queue before it is heard, and the wait must not move it."""
    chunk = samples.view(CapturedChunk)
    chunk.captured_at_in_seconds = captured_at_in_seconds
    return chunk


def capture_time(chunk: object) -> float | None:
    """When the last sample of a chunk was captured, on the monotonic clock; None when its source
    does not say."""
    return getattr(chunk, "captured_at_in_seconds", None)


def unstamped(chunk: object) -> object:
    """The samples of a chunk as a plain array, as the speech models and the rest of the runtime
    take them; a chunk with no stamp as it is."""
    return chunk.view(np.ndarray) if isinstance(chunk, CapturedChunk) else chunk


def stream_origin(captured_at_in_seconds: float | None, chunks: list[np.ndarray]) -> float | None:
    """When the first sample of a stream fed `chunks` in order was captured, from when the last
    chunk's last sample was; None when that is not known."""
    if captured_at_in_seconds is None:
        return None

    return captured_at_in_seconds - sum(len(chunk) for chunk in chunks) / SR


class InputStream(Protocol):
    @property
    def active(self) -> bool: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


CaptureCallback = Callable[[np.ndarray], None]
StreamFactory = Callable[[CaptureCallback], InputStream]


class MicrophoneUnavailable(RuntimeError):
    pass


class Mic:
    """Chunks from the default input device, stamped with when they were captured. Iterating
    blocks until the next chunk, and fails closed when the stream stops delivering audio."""

    def __init__(self, device: object | None = None, stream: StreamFactory | InputStream | None = None,
                 timeout_in_seconds: float = MICROPHONE_TIMEOUT_IN_SECONDS) -> None:
        self.q: queue.Queue[CapturedChunk] = queue.Queue(maxsize=MAX_QUEUED_CHUNKS)
        self._timeout_in_seconds = timeout_in_seconds
        self._failure: MicrophoneUnavailable | None = None
        self._is_listening = False
        self._last_capture_at: float | None = None
        try:
            self.stream = self._open_stream(device, stream)
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            raise self._mark_failed(error)

    def __enter__(self) -> Mic:
        failure = self._attempt_device_call(self.stream.start)
        if failure is not None:
            self._attempt_device_call(self.stream.close)
            raise failure
        self._is_listening = True
        return self

    def __exit__(self, exc_type: type[BaseException] | None, *rest: object) -> None:
        self._is_listening = False
        failure = self._attempt_device_call(self.stream.stop)
        close_failure = self._attempt_device_call(self.stream.close)
        failure = failure or close_failure
        if failure is not None and exc_type is None:
            raise failure

    def __iter__(self) -> Iterator[CapturedChunk]:
        while True:
            yield self._next_chunk()

    def _open_stream(self, device: object | None, stream: StreamFactory | InputStream | None) -> InputStream:
        if callable(stream):
            return stream(self._capture)
        if stream is not None:
            set_capture = getattr(stream, "set_capture", None)
            if set_capture is not None:
                set_capture(self._capture)
            return stream
        request = devices.InputRequest(sample_rate=SR, block_size=CHUNK, device=device)
        return devices.open_input(self._capture, request)

    def _capture(self, samples: np.ndarray) -> None:
        if self._failure is not None:
            return
        captured_at = time.monotonic()
        self._last_capture_at = captured_at
        try:
            self.q.put_nowait(stamped(samples.copy(), captured_at))
        except queue.Full:
            self._mark_failed()

    def _next_chunk(self) -> CapturedChunk:
        if self._failure is not None:
            raise self._failure

        deadline = time.monotonic() + self._timeout_in_seconds
        while True:
            if self._is_stream_stopped() or self._is_callback_stale():
                raise self._mark_failed()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise self._mark_failed()
            try:
                return self.q.get(timeout=min(remaining, STREAM_CHECK_INTERVAL_IN_SECONDS))
            except queue.Empty:
                continue

    def _is_stream_stopped(self) -> bool:
        if not self._is_listening:
            return False
        try:
            return not getattr(self.stream, "active", True)
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            raise self._mark_failed(error)

    def _is_callback_stale(self) -> bool:
        if self._last_capture_at is None:
            return False
        return time.monotonic() - self._last_capture_at > self._timeout_in_seconds

    def _mark_failed(self, error: BaseException | None = None) -> MicrophoneUnavailable:
        if self._failure is None:
            self._failure = MicrophoneUnavailable(MICROPHONE_ERROR_MESSAGE)
            self._failure.__cause__ = error
        self._discard_queued_chunks()
        return self._failure

    def _attempt_device_call(self, operation: Callable[[], None]) -> MicrophoneUnavailable | None:
        try:
            operation()
        except Exception as error:  # noqa: BLE001  raw device errors stay behind the stable failure
            return self._mark_failed(error)
        return None

    def _discard_queued_chunks(self) -> None:
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return


class FileSource:
    """A wav file as chunks, at real-time speed by default (so latencies mean something),
    followed by `tail_s` of silence so the endpointer can close the utterance. At real-time
    speed each chunk is stamped with when a microphone would have captured it."""

    def __init__(self, path: str, realtime: bool = True, tail_s: float = 1.5):
        import soundfile as sf
        x, sr = sf.read(path, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
        if sr != SR and len(x):
            n = int(round(len(x) * SR / sr))
            x = np.interp(np.linspace(0, len(x), n, endpoint=False), np.arange(len(x)), x).astype(np.float32)
        self.speech_s = len(x) / SR
        self.x = np.concatenate([x, np.zeros(int(tail_s * SR), dtype=np.float32)])
        self.realtime = realtime

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def __iter__(self):
        t0 = time.monotonic()
        for i in range(0, len(self.x) - CHUNK + 1, CHUNK):
            chunk = self.x[i:i + CHUNK]
            if not self.realtime:
                yield chunk
                continue
            due = t0 + (i + CHUNK) / SR
            wait = due - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            yield stamped(chunk, due)


class LevelMeter:
    """The loudness of one chunk as a number from 0 to 1, between a floor and a ceiling.

    Only the measurement leaves this module: the audio itself never does.
    """

    def __init__(self, floor: float = 0.004, ceiling: float = 0.2):
        self.floor, self.ceiling = floor, max(ceiling, floor + 1e-6)

    def level(self, chunk) -> float:
        try:
            values = np.asarray(chunk, dtype=np.float32)
        except (TypeError, ValueError):
            return 0.0
        rms = float(np.sqrt(np.mean(np.square(values)))) if values.size else 0.0
        return min(1.0, max(0.0, (rms - self.floor) / (self.ceiling - self.floor)))


class Endpointer:
    """Energy-based utterance boundaries.

    feed(chunk) -> "start" when speech begins, "end" once `silence_ms` of quiet followed
    speech, else None. The noise floor adapts while nobody speaks. `speech_end_time` is the
    time.perf_counter() at which the last loud chunk arrived: the reference point of the
    action-start latency.
    """

    def __init__(self, silence_ms: int = 400, min_speech_ms: int = 160, ratio: float = 3.0, floor: float = 0.004):
        self.silence_chunks = max(1, silence_ms // 80)
        self.min_chunks = max(1, min_speech_ms // 80)
        self.ratio, self.floor = ratio, floor
        self.noise = floor
        self.reset()

    @property
    def quiet_ms(self) -> float:
        """How long it has been quiet inside the current utterance."""
        return self.quiet * 80.0 if self.in_speech else 0.0

    def close(self) -> str:
        """End the current utterance now (the caller decided that the command is complete)."""
        end = self.speech_end_time
        self.reset()
        self.speech_end_time = end
        return "end"

    def reset(self):
        self.in_speech = False
        self.loud = 0
        self.quiet = 0
        self.speech_end_time = None

    def feed(self, chunk) -> str | None:
        rms = float(np.sqrt(np.mean(np.square(chunk)))) if len(chunk) else 0.0
        is_loud = rms > max(self.floor, self.noise * self.ratio)
        if not self.in_speech:
            if is_loud:
                self.loud += 1
                if self.loud >= self.min_chunks:
                    self.in_speech, self.quiet = True, 0
                    self.speech_end_time = time.perf_counter()
                    return "start"
            else:
                self.loud = 0
                if rms > 0.0:                 # a closed microphone is not a quiet room: it says nothing of the noise
                    self.noise = 0.95 * self.noise + 0.05 * max(rms, 1e-5)
            return None
        if is_loud:
            self.quiet = 0
            self.speech_end_time = time.perf_counter()
            return None
        self.quiet += 1
        if self.quiet >= self.silence_chunks:
            end = self.speech_end_time
            self.reset()
            self.speech_end_time = end
            return "end"
        return None
