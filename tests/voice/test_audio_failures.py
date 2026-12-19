from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np
import pytest

from runtime.audio import CHUNK, MAX_QUEUED_CHUNKS, MICROPHONE_ERROR_MESSAGE, Mic, MicrophoneUnavailable, capture_time


class FakeStream:
    def __init__(self) -> None:
        self.capture: Callable[[np.ndarray], None] | None = None
        self.active = False
        self.stopped = True
        self.calls: list[str] = []

    def set_capture(self, capture: Callable[[np.ndarray], None]) -> None:
        self.capture = capture

    def start(self) -> None:
        self.calls.append("start")
        self.active = True
        self.stopped = False

    def stop(self) -> None:
        self.calls.append("stop")
        self.active = False
        self.stopped = True

    def close(self) -> None:
        self.calls.append("close")

    def emit(self, value: float) -> None:
        assert self.capture is not None

        self.capture(np.full(CHUNK, value, dtype=np.float32))


class FailingStream(FakeStream):
    def __init__(self, failing_call: str, error: Exception) -> None:
        super().__init__()
        self.failing_call = failing_call
        self.error = error

    def start(self) -> None:
        if self.failing_call == "start":
            self.calls.append("start")
            raise self.error
        super().start()

    def stop(self) -> None:
        if self.failing_call == "stop":
            self.calls.append("stop")
            raise self.error
        super().stop()

    def close(self) -> None:
        if self.failing_call == "close":
            self.calls.append("close")
            raise self.error
        super().close()


class ClosedDeviceStream:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls: list[str] = []

    @property
    def active(self) -> bool:
        raise self.error

    def start(self) -> None:
        self.calls.append("start")

    def stop(self) -> None:
        self.calls.append("stop")

    def close(self) -> None:
        self.calls.append("close")


def opened(timeout_in_seconds: float = 0.05) -> tuple[FakeStream, Mic]:
    stream = FakeStream()

    def open_stream(capture: Callable[[np.ndarray], None]) -> FakeStream:
        stream.set_capture(capture)
        return stream

    return stream, Mic(stream=open_stream, timeout_in_seconds=timeout_in_seconds)


def test_quiet_silence_from_an_active_microphone_is_delivered_without_failing() -> None:
    stream, mic = opened()

    with mic as source:
        stream.emit(0.0)
        chunk = next(iter(source))

    assert not chunk.any() and capture_time(chunk) is not None
    assert stream.calls == ["start", "stop", "close"]


def test_a_callback_that_stops_delivering_fails_closed_with_an_actionable_error() -> None:
    _, mic = opened(0.05)
    started_at = time.monotonic()

    with mic as source:
        with pytest.raises(MicrophoneUnavailable) as raised:
            next(iter(source))

    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "microphone" in str(raised.value) and "input device" in str(raised.value)
    assert time.monotonic() - started_at < 1.0


def test_an_inactive_stream_fails_closed_without_waiting_for_the_timeout() -> None:
    stream, mic = opened(1.0)

    with mic as source:
        stream.active = False
        started_at = time.monotonic()
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))

        assert time.monotonic() - started_at < 0.5


def test_a_stream_that_stops_while_waiting_fails_closed_within_a_bounded_wakeup() -> None:
    stream, mic = opened(1.0)

    with mic as source:
        stopper = threading.Thread(target=lambda: setattr(stream, "active", False), daemon=True)
        stopper.start()
        started_at = time.monotonic()
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))

        assert time.monotonic() - started_at < 0.5
        stopper.join(1.0)


def test_failure_discards_queued_chunks_and_does_not_become_healthy_again() -> None:
    stream, mic = opened(1.0)

    with mic as source:
        stream.emit(0.7)
        stream.active = False
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))

        assert mic.q.empty()
        stream.emit(0.9)
        assert mic.q.empty()
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))


def test_audio_queued_before_the_callback_stopped_is_not_delivered_late() -> None:
    stream, mic = opened(0.05)

    with mic as source:
        stream.emit(0.7)
        time.sleep(0.1)
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))

        assert mic.q.empty()


def test_queue_overflow_fails_closed_instead_of_joining_audio_across_a_gap() -> None:
    stream, mic = opened(1.0)

    with mic as source:
        for index in range(MAX_QUEUED_CHUNKS + 1):
            stream.emit(float(index))
        with pytest.raises(MicrophoneUnavailable) as raised:
            next(iter(source))

        assert mic.q.empty()
        assert str(raised.value) == MICROPHONE_ERROR_MESSAGE


def test_a_slow_consumer_within_capacity_receives_every_chunk_in_order() -> None:
    stream, mic = opened(1.0)

    with mic as source:
        for index in range(MAX_QUEUED_CHUNKS):
            stream.emit(float(index))
        chunks = iter(source)
        values = [int(next(chunks)[0]) for _ in range(MAX_QUEUED_CHUNKS)]

        assert values == list(range(MAX_QUEUED_CHUNKS))
        assert mic.q.empty()


def test_an_injected_stream_instance_receives_the_capture_callback() -> None:
    stream = FakeStream()
    mic = Mic(stream=stream, timeout_in_seconds=0.05)

    with mic as source:
        stream.emit(0.25)
        assert float(next(iter(source))[0]) == 0.25


def test_stream_creation_failure_raises_only_a_redacted_microphone_error() -> None:
    error = RuntimeError("PortAudio failed for /Users/someone/private.log")

    def open_stream(_capture: Callable[[np.ndarray], None]) -> FakeStream:
        raise error

    with pytest.raises(MicrophoneUnavailable) as raised:
        Mic(stream=open_stream)

    assert raised.value.__cause__ is error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private.log" not in str(raised.value)


def test_start_failure_closes_the_stream_and_raises_only_a_redacted_error() -> None:
    error = RuntimeError("device /Users/someone/private.log")
    stream = FailingStream("start", error)
    mic = Mic(stream=stream, timeout_in_seconds=0.05)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with mic:
            pass

    assert stream.calls == ["start", "close"]
    assert raised.value.__cause__ is error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private.log" not in str(raised.value)


def test_stop_failure_still_closes_the_stream_and_raises_only_a_redacted_error() -> None:
    error = RuntimeError("closed device /Users/someone/private.log")
    stream = FailingStream("stop", error)
    mic = Mic(stream=stream, timeout_in_seconds=0.05)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with mic:
            pass

    assert stream.calls == ["start", "stop", "close"]
    assert raised.value.__cause__ is error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private.log" not in str(raised.value)


def test_close_failure_is_reported_as_only_a_redacted_microphone_error() -> None:
    error = RuntimeError("closed device /Users/someone/private.log")
    stream = FailingStream("close", error)
    mic = Mic(stream=stream, timeout_in_seconds=0.05)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with mic:
            pass

    assert stream.calls == ["start", "stop", "close"]
    assert raised.value.__cause__ is error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private.log" not in str(raised.value)


def test_closed_device_failure_while_polling_raises_only_a_redacted_error() -> None:
    error = RuntimeError("closed device /Users/someone/private.log")
    stream = ClosedDeviceStream(error)
    mic = Mic(stream=stream, timeout_in_seconds=0.05)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with mic as source:
            next(iter(source))

    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert raised.value.__cause__ is error
    assert "private.log" not in str(raised.value)
