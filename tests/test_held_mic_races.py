from __future__ import annotations

import threading

import numpy as np
import pytest

from runtime.audio import CHUNK
from runtime.heldmic import HeldMic, MicrophoneUnavailable, capture_ownership
from runtime.holdstate import HoldPress

WAIT = 2.0
SHORT_WAIT = 0.05


class FakeKey:
    def __init__(self) -> None:
        self._open = False
        self.lost = False
        self.pressed = None
        self.released = None
        self.open_hook = None

    @property
    def open(self) -> bool:
        value = self._open
        if self.open_hook is not None:
            self.open_hook(threading.current_thread())
        return value

    @open.setter
    def open(self, value: bool) -> None:
        self._open = value

    def on_press(self, callback) -> None:
        self.pressed = callback

    def on_release(self, callback) -> None:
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
    def __init__(self, capture) -> None:
        self.capture = capture
        self.calls = []
        self.started, self.stopped = threading.Event(), threading.Event()

    def start(self) -> None:
        self.calls.append("start")
        self.stopped.clear()
        self.started.set()

    def stop(self) -> None:
        self.calls.append("stop")
        self.stopped.set()

    def close(self) -> None:
        self.calls.append("close")


class CapturingInput(FakeInput):
    def start(self) -> None:
        super().start()
        self.capture(voice(0.5))


def opened(key=None, clock=lambda: 42.0):
    key = FakeKey() if key is None else key
    inputs = []

    def open_input(capture):
        inputs.append(CapturingInput(capture))
        return inputs[-1]

    return key, HeldMic(key, open_input=open_input, clock=clock), inputs


def voice(level: float = 0.5) -> np.ndarray:
    return np.full(CHUNK, level, dtype=np.float32)


def test_a_pre_held_press_is_stamped_before_the_switch_starts():
    key = FakeKey()
    key.open = True
    inputs = []
    microphone = HeldMic(key, open_input=lambda capture: inputs.append(CapturingInput(capture)) or inputs[-1],
                         clock=lambda: 42.0)
    observed = []
    key.open_hook = lambda thread: observed.append(microphone._switch.is_alive()) if not observed else None

    with microphone as source:
        chunk = next(iter(source))

    assert observed == [False]
    assert capture_ownership(chunk) == (1, True)


class ObservedLock:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.owner = None

    def __enter__(self) -> None:
        self._lock.acquire()
        self.owner = threading.current_thread()

    def __exit__(self, *exc) -> None:
        self.owner = None
        self._lock.release()


class LockCheckingKey(FakeKey):
    def __init__(self) -> None:
        super().__init__()
        self.mic_lock = None
        self.observed_under_lock = False
        self.press_state = None

    def _check_lock(self) -> None:
        if self.mic_lock is not None and self.mic_lock.owner is threading.current_thread():
            self.observed_under_lock = True

    @property
    def open(self) -> bool:
        self._check_lock()
        return self._open

    @open.setter
    def open(self, value: bool) -> None:
        self._open = value

    @property
    def current_press(self):
        self._check_lock()
        return self.press_state

    @property
    def lost(self) -> bool:
        self._check_lock()
        return False

    @lost.setter
    def lost(self, value: bool) -> None:
        pass


def test_key_properties_are_never_read_while_the_mic_lock_is_held():
    key = LockCheckingKey()
    key.press_state = HoldPress()
    inputs = []
    microphone = HeldMic(key, open_input=lambda capture: inputs.append(FakeInput(capture)) or inputs[-1],
                         clock=lambda: 42.0)
    key.mic_lock = ObservedLock()
    microphone._lock = key.mic_lock

    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)
        inputs[0].capture(voice(0.5))
        assert next(chunks).any()
        key.let_go()
        inputs[0].capture(voice(0.25))
        assert next(chunks).any()
        assert inputs[0].stopped.wait(WAIT)

    assert not key.observed_under_lock


class PausedKey(FakeKey):
    def __init__(self) -> None:
        super().__init__()
        self._lost = False
        self.lost_checks = 0
        self.capture_thread = None
        self.lost_reached = threading.Event()
        self.resume_lost = threading.Event()
        self.pause_lost = False

    @property
    def lost(self) -> bool:
        if threading.current_thread() is self.capture_thread:
            self.lost_checks += 1
            if self.pause_lost and self.lost_checks == 2:
                self.pause_lost = False
                self.lost_reached.set()
                self.resume_lost.wait(WAIT)
        return self._lost

    @lost.setter
    def lost(self, value: bool) -> None:
        self._lost = value


def test_a_stale_release_capture_does_not_mark_the_next_press_released():
    key = PausedKey()
    inputs = []
    microphone = HeldMic(key, open_input=lambda capture: inputs.append(FakeInput(capture)) or inputs[-1],
                         clock=lambda: 42.0)

    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)

        key.let_go()
        key.pause_lost = True
        worker = threading.Thread(target=inputs[0].capture, args=(voice(0.5),))
        key.capture_thread = worker
        worker.start()
        assert key.lost_reached.wait(WAIT)
        key.press()
        key.resume_lost.set()
        worker.join(WAIT)
        assert not worker.is_alive()

        inputs[0].capture(voice(0.4))
        held = next(chunks)
        assert capture_ownership(held) == (2, True)

        key.let_go()
        assert not inputs[0].stopped.wait(SHORT_WAIT)

        inputs[0].capture(voice(0.25))
        final = next(chunks)
        assert capture_ownership(final) == (2, False)
        assert inputs[0].stopped.wait(WAIT)


def test_a_lost_key_before_start_fails_without_starting_the_device():
    key, microphone, inputs = opened()
    key.open_hook = lambda thread: setattr(key, "lost", True) if thread.name == "microphone" else None

    with microphone as source:
        key.press()
        with pytest.raises(MicrophoneUnavailable):
            next(iter(source))

    assert inputs[0].calls == ["close"]


def test_a_closed_microphone_ignores_late_presses_and_captures():
    ticks = []

    def clock() -> float:
        ticks.append(42.0)
        return 42.0

    key, microphone, inputs = opened(clock=clock)
    with microphone as source:
        chunks = iter(source)
        key.press()
        assert inputs[0].started.wait(WAIT)
        next(chunks)
        epoch = microphone._ownership[0]

    key.press()
    before = len(ticks)
    inputs[0].capture(voice(0.7))

    assert microphone._ownership[0] == epoch
    assert len(ticks) == before
