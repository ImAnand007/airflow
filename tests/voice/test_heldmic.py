import threading

import numpy as np

from runtime.activation import Activation, HoldKey, Settings
from runtime.audio import CHUNK, Endpointer, capture_time
from runtime.heldmic import HeldMic

WAIT = 2.0


class FakeKey:
    def __init__(self):
        self.open = False
        self.pressed = None

    def on_press(self, callback):
        self.pressed = callback

    def press(self):
        self.open = True
        self.pressed()

    def let_go(self):
        self.open = False


class FakeInput:
    def __init__(self, capture):
        self.capture = capture
        self.calls = []
        self.started, self.stopped = threading.Event(), threading.Event()

    def start(self):
        self.calls.append("start")
        self.stopped.clear()
        self.started.set()

    def stop(self):
        self.calls.append("stop")
        self.started.clear()
        self.stopped.set()

    def close(self):
        self.calls.append("close")


def opened():
    key, inputs = FakeKey(), []

    def open_input(capture):
        inputs.append(FakeInput(capture))
        return inputs[-1]

    return key, HeldMic(key, open_input=open_input, clock=lambda: 42.0), inputs


def voice(level=0.5):
    return np.full(CHUNK, level, dtype=np.float32)


def test_nothing_is_captured_until_the_key_goes_down_and_the_listener_still_turns():
    key, mic, inputs = opened()
    with mic as source:
        chunk = next(iter(source))

        assert inputs[0].calls == []
        assert len(chunk) == CHUNK and not chunk.any() and capture_time(chunk) == 42.0


def test_a_press_starts_the_device_and_wakes_the_listener_at_once():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        woken = next(chunks)

        assert inputs[0].started.wait(WAIT) and not woken.any()

        inputs[0].capture(voice(0.5))
        inputs[0].capture(voice(0.25))
        assert [float(next(chunks)[0]), float(next(chunks)[0])] == [0.5, 0.25]


def test_the_chunk_the_key_was_let_go_in_is_heard_and_then_the_device_stops():
    key, mic, inputs = opened()
    with mic as source:
        chunks = iter(source)
        key.press()
        next(chunks)
        assert inputs[0].started.wait(WAIT)

        inputs[0].capture(voice(0.5))
        key.let_go()
        assert not inputs[0].stopped.is_set()              # one more chunk is due
        inputs[0].capture(voice(0.25))

        assert inputs[0].stopped.wait(WAIT)
        assert [float(next(chunks)[0]), float(next(chunks)[0])] == [0.5, 0.25]
        assert not next(chunks).any()                      # silence again, and the listener turns


def test_a_second_press_starts_the_device_again():
    key, mic, inputs = opened()
    with mic:
        key.press()
        assert inputs[0].started.wait(WAIT)
        key.let_go()
        inputs[0].capture(voice())
        assert inputs[0].stopped.wait(WAIT)

        key.press()
        assert inputs[0].started.wait(WAIT)
    assert inputs[0].calls == ["start", "stop", "start", "stop", "close"]


def test_a_key_let_go_before_the_device_started_leaves_it_closed():
    key, mic, inputs = opened()
    with mic as source:
        key.open = False
        key.pressed()                                      # down and up before the switch looked
        chunks = iter(source)

        assert not next(chunks).any() and not next(chunks).any()
        assert not mic._capturing.is_set()
    assert inputs[0].calls == ["close"]


def test_leaving_stops_a_started_device_and_closes_it():
    key, mic, inputs = opened()
    with mic:
        key.press()
        assert inputs[0].started.wait(WAIT)

    assert inputs[0].calls == ["start", "stop", "close"]


def test_a_closed_microphone_does_not_teach_the_endpointer_that_the_room_is_silent():
    endpointer = Endpointer()
    for _ in range(40):
        endpointer.feed(voice(0.006))                      # a noisy room, heard during a hold
    learnt = endpointer.noise

    for _ in range(200):
        endpointer.feed(np.zeros(CHUNK, dtype=np.float32))

    assert endpointer.noise == learnt


def test_a_press_calls_what_the_key_already_called_and_then_the_new_listener():
    calls = []
    key = HoldKey("right_option", on_down=lambda: calls.append("earlier"))
    activation = Activation(Settings(mode="hold"), key=key)

    activation.on_press(lambda: calls.append("microphone"))
    key.handle("flags", 61, 0x80000)

    assert calls == ["earlier", "microphone"] and activation.open is True


def test_only_a_held_key_has_a_press_to_listen_for():
    key = HoldKey("right_option")
    Activation(Settings(mode="always"), key=key).on_press(lambda: None)

    assert key.on_down is None
