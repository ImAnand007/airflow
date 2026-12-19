from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np
import pytest

from runtime.heldmic import MICROPHONE_ERROR_MESSAGE, HeldMic, MicrophoneUnavailable

WAIT = 2.0


class FakeKey:
    def __init__(self) -> None:
        self.open = False
        self.lost = False
        self.pressed: Callable[[], None] | None = None

    def on_press(self, callback: Callable[[], None]) -> None:
        self.pressed = callback

    def press(self) -> None:
        self.open = True
        if self.pressed is not None:
            self.pressed()


class FakeInput:
    def __init__(self, stop_error: Exception | None = None,
                 close_error: Exception | None = None) -> None:
        self.stop_error = stop_error
        self.close_error = close_error
        self.calls: list[str] = []
        self.started = threading.Event()

    def start(self) -> None:
        self.calls.append("start")
        self.started.set()

    def stop(self) -> None:
        self.calls.append("stop")
        if self.stop_error is not None:
            raise self.stop_error

    def close(self) -> None:
        self.calls.append("close")
        if self.close_error is not None:
            raise self.close_error


def microphone_with(key: FakeKey, stream: FakeInput) -> HeldMic:
    def open_input(capture: Callable[[np.ndarray], None]) -> FakeInput:
        return stream

    return HeldMic(key, open_input=open_input, clock=lambda: 42.0)


def test_a_stop_failure_during_shutdown_raises_a_stable_error_and_still_closes() -> None:
    stop_error = RuntimeError("raw stop: /Users/someone/private")
    key = FakeKey()
    stream = FakeInput(stop_error=stop_error)
    microphone = microphone_with(key, stream)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with microphone:
            key.press()
            assert stream.started.wait(WAIT)

    assert raised.value.__cause__ is stop_error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)
    assert stream.calls == ["start", "stop", "close"]


def test_a_stop_failure_during_shutdown_does_not_mask_a_body_error() -> None:
    body_error = RuntimeError("body failed")
    key = FakeKey()
    stream = FakeInput(stop_error=RuntimeError("raw stop"))
    microphone = microphone_with(key, stream)

    with pytest.raises(RuntimeError) as raised:
        with microphone:
            key.press()
            assert stream.started.wait(WAIT)
            raise body_error

    assert raised.value is body_error
    assert stream.calls == ["start", "stop", "close"]


def test_a_stop_failure_observed_before_shutdown_is_not_raised_again() -> None:
    key = FakeKey()
    stream = FakeInput(stop_error=RuntimeError("raw stop"))
    microphone = microphone_with(key, stream)

    with microphone as source:
        chunks = iter(source)
        key.press()
        assert stream.started.wait(WAIT)
        key.lost = True

        with pytest.raises(MicrophoneUnavailable):
            next(chunks)

    assert stream.calls == ["start", "stop", "close"]


def test_a_close_failure_after_an_observed_failure_is_not_raised_again() -> None:
    key = FakeKey()
    stream = FakeInput(stop_error=RuntimeError("raw stop"), close_error=RuntimeError("raw close"))
    microphone = microphone_with(key, stream)

    with microphone as source:
        chunks = iter(source)
        key.press()
        assert stream.started.wait(WAIT)
        key.lost = True

        with pytest.raises(MicrophoneUnavailable):
            next(chunks)

    assert stream.calls == ["start", "stop", "close"]


def test_a_close_failure_during_shutdown_raises_a_stable_error() -> None:
    close_error = RuntimeError("raw close: /Users/someone/private")
    key = FakeKey()
    stream = FakeInput(close_error=close_error)
    microphone = microphone_with(key, stream)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with microphone:
            pass

    assert raised.value.__cause__ is close_error
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)
    assert stream.calls == ["close"]


def test_a_close_failure_during_shutdown_does_not_mask_a_body_error() -> None:
    body_error = RuntimeError("body failed")
    key = FakeKey()
    stream = FakeInput(close_error=RuntimeError("raw close"))
    microphone = microphone_with(key, stream)

    with pytest.raises(RuntimeError) as raised:
        with microphone:
            raise body_error

    assert raised.value is body_error
    assert stream.calls == ["close"]
