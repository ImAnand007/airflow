from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np
import pytest

from runtime.audio import CHUNK, MicrophoneUnavailable
from runtime.heldmic import MICROPHONE_ERROR_MESSAGE, HeldMic

WAIT = 2.0


class FakeKey:
    def __init__(self) -> None:
        self.open = False
        self.pressed: Callable[[], None] | None = None
        self.released: Callable[[], None] | None = None

    def on_press(self, callback: Callable[[], None]) -> None:
        self.pressed = callback

    def on_release(self, callback: Callable[[], None]) -> None:
        self.released = callback

    def press(self) -> None:
        self.open = True
        if self.pressed is not None:
            self.pressed()

    def let_go(self) -> None:
        self.open = False
        if self.released is not None:
            self.released()


class FakeInput:
    def __init__(self, capture: Callable[[np.ndarray], None]) -> None:
        self.capture = capture
        self.calls: list[str] = []
        self.started, self.stopped = threading.Event(), threading.Event()

    def start(self) -> None:
        self.calls.append("start")
        self.stopped.clear()
        self.started.set()

    def stop(self) -> None:
        self.calls.append("stop")
        self.started.clear()
        self.stopped.set()

    def close(self) -> None:
        self.calls.append("close")


class ProbeInput(FakeInput):
    def __init__(self, capture: Callable[[np.ndarray], None], is_active: bool = True,
                 probe_error: Exception | None = None) -> None:
        super().__init__(capture)
        self.is_active = is_active
        self.probe_error = probe_error

    @property
    def active(self) -> bool:
        if self.probe_error is not None:
            raise self.probe_error
        return self.is_active


class ObservedLock:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.owner: threading.Thread | None = None

    def __enter__(self) -> None:
        self._lock.acquire()
        self.owner = threading.current_thread()

    def __exit__(self, *exc: object) -> None:
        self.owner = None
        self._lock.release()


class WatchedInput(FakeInput):
    def __init__(self, capture: Callable[[np.ndarray], None]) -> None:
        super().__init__(capture)
        self.lock: ObservedLock | None = None
        self.probe_reads: list[tuple[str, bool]] = []
        self.enough_probes = threading.Event()

    @property
    def active(self) -> bool:
        owner = self.lock.owner if self.lock is not None else None
        self.probe_reads.append((threading.current_thread().name, owner is threading.current_thread()))
        if len(self.probe_reads) >= 2:
            self.enough_probes.set()
        return True


def opened(
    stream_factory: Callable[[Callable[[np.ndarray], None]], FakeInput] = FakeInput,
) -> tuple[FakeKey, HeldMic, list[FakeInput]]:
    key = FakeKey()
    inputs: list[FakeInput] = []

    def open_input(capture: Callable[[np.ndarray], None]) -> FakeInput:
        stream = stream_factory(capture)
        inputs.append(stream)
        return stream

    return key, HeldMic(key, open_input=open_input, clock=lambda: 42.0), inputs


def voice(level: float = 0.5) -> np.ndarray:
    return np.full(CHUNK, level, dtype=np.float32)


def test_an_inactive_stream_after_start_fails_closed_without_silence() -> None:
    key, microphone, inputs = opened(lambda capture: ProbeInput(capture, is_active=False))
    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)

        with pytest.raises(MicrophoneUnavailable) as raised:
            next(chunks)

        assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
        assert inputs[0].stopped.wait(WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_stream_that_becomes_inactive_while_held_fails_instead_of_producing_silence() -> None:
    key, microphone, inputs = opened(lambda capture: ProbeInput(capture))
    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        assert not next(chunks).any()

        inputs[0].is_active = False
        with pytest.raises(MicrophoneUnavailable) as raised:
            next(chunks)

        assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
        assert inputs[0].stopped.wait(WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_throwing_active_probe_fails_without_leaking_raw_device_detail() -> None:
    raw_error = RuntimeError("PortAudio probe failed: /Users/someone/private")
    key, microphone, inputs = opened(lambda capture: ProbeInput(capture, probe_error=raw_error))
    with microphone as source:
        chunks = iter(source)
        key.press()

        with pytest.raises(MicrophoneUnavailable) as raised:
            next(chunks)

        assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
        assert raised.value.__cause__ is raw_error
        assert "private" not in str(raised.value)
        assert inputs[0].stopped.wait(WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_stream_without_an_active_probe_keeps_delivering_audio() -> None:
    key, microphone, inputs = opened()
    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        assert not next(chunks).any()

        inputs[0].capture(voice(0.5))
        assert float(next(chunks)[0]) == 0.5

        key.let_go()
        inputs[0].capture(voice(0.25))
        assert inputs[0].stopped.wait(WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_active_is_probed_on_the_switch_thread_without_locks_or_capture_callbacks() -> None:
    key, microphone, inputs = opened(lambda capture: WatchedInput(capture))
    stream = inputs[0]
    stream.lock = ObservedLock()
    microphone._lock = stream.lock

    with microphone as source:
        chunks = iter(source)
        key.press()
        assert stream.started.wait(WAIT)
        assert stream.enough_probes.wait(WAIT)
        assert not next(chunks).any()

        worker = threading.Thread(target=stream.capture, args=(voice(0.5),), name="audio-callback")
        worker.start()
        worker.join(WAIT)
        assert not worker.is_alive()
        assert float(next(chunks)[0]) == 0.5

    assert stream.probe_reads
    assert all(name == "microphone" for name, _ in stream.probe_reads)
    assert not any(is_under_lock for _, is_under_lock in stream.probe_reads)


def test_a_captured_chunk_keeps_a_private_copy_of_the_borrowed_buffer() -> None:
    key, microphone, inputs = opened()
    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        assert not next(chunks).any()

        borrowed = voice(0.5)
        inputs[0].capture(borrowed)
        borrowed.fill(-1.0)

        captured = next(chunks)
        assert float(captured[0]) == 0.5
        assert np.all(captured == 0.5)
