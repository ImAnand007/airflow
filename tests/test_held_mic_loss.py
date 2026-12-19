from __future__ import annotations

import threading

import numpy as np
import pytest

from runtime.audio import CHUNK
from runtime.heldmic import HeldMic, MicrophoneUnavailable, capture_ownership

WAIT = 2.0
BOUNDED_WAIT = 1.0


class FakeKey:
    def __init__(self) -> None:
        self.open = False
        self.lost = False
        self.pressed = None
        self.released = None

    def on_press(self, callback) -> None:
        self.pressed = callback

    def on_release(self, callback) -> None:
        self.released = callback

    def press(self) -> None:
        self.open = True
        self.pressed()

    def let_go(self) -> None:
        self.open = False
        if self.released is not None:
            self.released()


class PlainKey:
    def __init__(self) -> None:
        self.open = False
        self.pressed = None

    def on_press(self, callback) -> None:
        self.pressed = callback

    def press(self) -> None:
        self.open = True
        self.pressed()

    def let_go(self) -> None:
        self.open = False


class FakeInput:
    def __init__(self, capture, start_error=None, stop_error=None) -> None:
        self.capture = capture
        self.start_error = start_error
        self.stop_error = stop_error
        self.calls = []
        self.started, self.stopped = threading.Event(), threading.Event()

    def start(self) -> None:
        self.calls.append("start")
        if self.start_error is not None:
            raise self.start_error
        self.stopped.clear()
        self.started.set()

    def stop(self) -> None:
        self.calls.append("stop")
        if self.stop_error is not None:
            raise self.stop_error
        self.started.clear()
        self.stopped.set()

    def close(self) -> None:
        self.calls.append("close")


def opened(key=None, **input_arguments):
    key = FakeKey() if key is None else key
    inputs = []

    def open_input(capture):
        inputs.append(FakeInput(capture, **input_arguments))
        return inputs[-1]

    return key, HeldMic(key, open_input=open_input, clock=lambda: 42.0), inputs


def voice(level: float = 0.5) -> np.ndarray:
    return np.full(CHUNK, level, dtype=np.float32)


def read_failure(chunks):
    with pytest.raises(MicrophoneUnavailable) as raised:
        next(chunks)
    return raised.value


def test_lost_activation_fails_closed_and_stops_the_device_without_audio_callbacks():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)

        key.lost = True
        failure = read_failure(chunks)

        assert isinstance(failure, RuntimeError)
        assert inputs[0].stopped.is_set()

    assert inputs[0].calls == ["start", "stop", "close"]


def test_speech_queued_before_a_loss_is_not_released_to_the_consumer():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)
        inputs[0].capture(voice(0.5))

        key.lost = True
        with pytest.raises(MicrophoneUnavailable):
            next(chunks)

        assert inputs[0].stopped.is_set()

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_start_failure_reaches_the_consumer_as_a_stable_error_and_still_closes():
    key, mic, inputs = opened(start_error=RuntimeError("raw start boom"))
    with mic as source:
        chunks = iter(source)
        key.press()
        failure = read_failure(chunks)

        assert isinstance(failure, RuntimeError)
        assert "raw start boom" not in str(failure)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_stop_failure_reaches_the_consumer_as_a_stable_error_and_still_closes():
    key, mic, inputs = opened(stop_error=RuntimeError("raw stop boom"))
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)
        key.let_go()

        failure = read_failure(chunks)

        assert isinstance(failure, RuntimeError)
        assert "raw stop boom" not in str(failure)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_release_wakes_the_switch_and_stops_without_waiting_for_an_audio_callback():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)

        key.let_go()

        assert not inputs[0].stopped.is_set()
        assert inputs[0].stopped.wait(BOUNDED_WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_release_keeps_the_final_chunk_during_the_bounded_grace_period():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)
        inputs[0].capture(voice(0.5))

        key.let_go()
        assert not inputs[0].stopped.is_set()
        inputs[0].capture(voice(0.25))

        assert inputs[0].stopped.wait(WAIT)
        assert [float(next(chunks)[0]), float(next(chunks)[0])] == [0.5, 0.25]

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_rapid_repress_keeps_the_new_press_ownership_and_the_device_running():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)

        key.let_go()
        key.press()
        inputs[0].capture(voice(0.4))
        captured = next(chunks)

        assert capture_ownership(captured) == (2, True)
        assert not inputs[0].stopped.is_set()
        assert inputs[0].calls == ["start"]

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_key_without_release_or_lost_support_still_hears_its_final_chunk_and_stops():
    key, mic, inputs = opened(key=PlainKey())
    with mic as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        assert not next(chunks).any()
        inputs[0].capture(voice(0.5))

        key.let_go()
        inputs[0].capture(voice(0.25))

        assert inputs[0].stopped.wait(WAIT)
        assert [float(next(chunks)[0]), float(next(chunks)[0])] == [0.5, 0.25]

    assert inputs[0].calls == ["start", "stop", "close"]
