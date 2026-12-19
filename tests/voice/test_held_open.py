from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

from runtime.audio import MicrophoneUnavailable
from runtime.heldmic import MICROPHONE_ERROR_MESSAGE, HeldMic


class FakeKey:
    def __init__(self, press_error: Exception | None = None,
                 release_error: Exception | None = None) -> None:
        self.open = False
        self.press_error = press_error
        self.release_error = release_error
        self.pressed: Callable[[], None] | None = None
        self.released: Callable[[], None] | None = None

    def on_press(self, callback: Callable[[], None]) -> None:
        if self.press_error is not None:
            raise self.press_error
        self.pressed = callback

    def on_release(self, callback: Callable[[], None]) -> None:
        if self.release_error is not None:
            raise self.release_error
        self.released = callback


class FakeInput:
    def __init__(self, close_error: Exception | None = None) -> None:
        self.close_error = close_error
        self.calls: list[str] = []

    def start(self) -> None:
        self.calls.append("start")

    def stop(self) -> None:
        self.calls.append("stop")

    def close(self) -> None:
        self.calls.append("close")
        if self.close_error is not None:
            raise self.close_error


def microphone_with(key: FakeKey, stream: FakeInput) -> HeldMic:
    def open_input(capture: Callable[[np.ndarray], None]) -> FakeInput:
        return stream

    return HeldMic(key, open_input=open_input, clock=lambda: 42.0)


def test_open_failure_is_a_stable_microphone_error_without_raw_detail() -> None:
    failure = RuntimeError("PortAudio denied: /Users/someone/private")
    key = FakeKey()

    def open_input(capture: Callable[[np.ndarray], None]) -> FakeInput:
        raise failure

    with pytest.raises(MicrophoneUnavailable) as raised:
        HeldMic(key, open_input=open_input, clock=lambda: 42.0)

    assert raised.value.__cause__ is failure
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)


def test_press_registration_failure_closes_the_stream_and_hides_raw_error() -> None:
    failure = RuntimeError("watch failed: /Users/someone/private")
    key = FakeKey(press_error=failure)
    stream = FakeInput()
    microphone = microphone_with(key, stream)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with microphone:
            pass

    assert raised.value.__cause__ is failure
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)
    assert stream.calls == ["close"]


def test_release_registration_failure_closes_the_stream_and_hides_raw_error() -> None:
    failure = RuntimeError("release watch failed: /Users/someone/private")
    key = FakeKey(release_error=failure)
    stream = FakeInput()
    microphone = microphone_with(key, stream)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with microphone:
            pass

    assert raised.value.__cause__ is failure
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)
    assert stream.calls == ["close"]


def test_close_failure_during_failed_registration_keeps_the_stable_error() -> None:
    registration_failure = RuntimeError("registration raw")
    close_failure = RuntimeError("close raw: /Users/someone/private")
    key = FakeKey(release_error=registration_failure)
    stream = FakeInput(close_error=close_failure)
    microphone = microphone_with(key, stream)

    with pytest.raises(MicrophoneUnavailable) as raised:
        with microphone:
            pass

    assert raised.value.__cause__ is registration_failure
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "private" not in str(raised.value)
    assert stream.calls == ["close"]
