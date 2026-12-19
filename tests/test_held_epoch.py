from __future__ import annotations

import threading

import numpy as np

from runtime.audio import CHUNK, stamped
from runtime.heldmic import HeldMic, capture_ownership, mark_ownership
from runtime.listening import listen
from runtime.phase import LongPhase
from runtime.safety import StopFlag

WAIT = 2.0


class FakeKey:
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
    def __init__(self, capture) -> None:
        self.capture = capture
        self.started = threading.Event()

    def start(self) -> None:
        self.started.set()

    def stop(self) -> None:
        pass

    def close(self) -> None:
        pass


def opened_microphone():
    key, inputs = FakeKey(), []

    def open_input(capture):
        inputs.append(FakeInput(capture))
        return inputs[-1]

    return key, HeldMic(key, open_input=open_input, clock=lambda: 42.0), inputs


def voice(level: float) -> np.ndarray:
    return np.full(CHUNK, level, dtype=np.float32)


def owned(level: float, captured_at: float, epoch: int, is_held: bool) -> np.ndarray:
    samples = np.full(CHUNK, level, dtype=np.float32)
    return mark_ownership(stamped(samples, captured_at), epoch, is_held)


class HeldActivation:
    mode, cancelled, open = "hold", False, True

    def text(self, text: str, lang: str) -> str:
        return text


class FakePointing:
    def __init__(self) -> None:
        self.origins = []
        self.updates = []

    def begin(self, origin) -> None:
        self.origins.append(origin)

    def hear(self, update) -> None:
        self.updates.append(update)

    def end(self) -> None:
        pass


class FakeExecutor:
    def __init__(self) -> None:
        self.stop = StopFlag()


class FakeReport:
    def __init__(self, transcript: str) -> None:
        self.transcript = transcript
        self.error = ""


class FakeLive:
    def __init__(self) -> None:
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.long_running = LongPhase()
        self.ex = FakeExecutor()
        self.fired = False
        self.submitted = 0
        self.started = 0
        self.cancelled = 0
        self.finished = []
        self.events = []

    def start(self) -> None:
        self.started += 1
        self.fired, self.submitted = False, 0

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled += 1

    def notify(self, kind: str, **fields) -> None:
        self.events.append((kind, fields))

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end=None) -> FakeReport:
        self.finished.append(command)
        return FakeReport(command)


class FakeUpdate:
    def __init__(self, text: str) -> None:
        self.text = text
        self.lang = "es"
        self.words = []


class FakeStream:
    def __init__(self, final: str) -> None:
        self.final = final
        self.fed = []

    def feed(self, chunk) -> list:
        self.fed.append(chunk.copy())
        return []

    def finish(self) -> FakeUpdate:
        return FakeUpdate(self.final)


class FakeBackend:
    def __init__(self, *finals: str) -> None:
        self.finals = list(finals)
        self.streams = []

    def stream(self) -> FakeStream:
        index = min(len(self.streams), len(self.finals) - 1)
        stream = FakeStream(self.finals[index])
        self.streams.append(stream)
        return stream


class ScriptEndpointer:
    quiet_ms, speech_end_time = 0.0, None

    def __init__(self, events: list[str | None]) -> None:
        self.events = iter(events)
        self.in_speech = False

    def feed(self, chunk) -> str | None:
        event = next(self.events, None)
        if event == "start":
            self.in_speech = True
        if event == "end":
            self.in_speech = False
        return event

    def close(self) -> str:
        return "end"

    def reset(self) -> None:
        self.in_speech = False


def test_audio_captured_before_a_press_is_not_accepted_after_the_key_goes_down():
    live, backend = FakeLive(), FakeBackend("abrí notas")
    source = [owned(0.2, 0.08, 0, False)]

    reports = list(listen(source, backend, live, "es", activation=HeldActivation(),
                          endpointer_factory=lambda: ScriptEndpointer(["start"])))

    assert reports == [] and live.started == 0 and backend.streams == []


def test_audio_captured_while_held_before_speech_stays_in_the_pre_roll():
    live, backend = FakeLive(), FakeBackend("abrí notas")
    source = [
        owned(0.0, 0.08, 0, False),
        owned(0.05, 0.16, 1, True),
        owned(0.2, 0.24, 1, True),
        owned(0.3, 0.32, 1, True),
        owned(0.1, 0.40, 1, False),
    ]

    reports = list(listen(source, backend, live, "es", once=True, activation=HeldActivation(),
                          endpointer_factory=lambda: ScriptEndpointer([None, None, None, "start", None])))

    fed = [round(float(chunk[0]), 2) for chunk in backend.streams[0].fed]
    assert fed == [0.05, 0.2, 0.3, 0.1]
    assert [report.transcript for report in reports] == ["abrí notas"]


def test_the_held_microphone_marks_idle_audio_and_each_capture_with_its_press_epoch():
    key, microphone, inputs = opened_microphone()
    with microphone as source:
        chunks = iter(source)
        idle = next(chunks)
        assert not idle.any() and capture_ownership(idle) == (0, False)

        key.press()
        woken = next(chunks)
        assert inputs[0].started.wait(WAIT)
        assert capture_ownership(woken) == (1, True)

        inputs[0].capture(voice(0.5))
        assert capture_ownership(next(chunks)) == (1, True)

        key.let_go()
        inputs[0].capture(voice(0.25))
        assert capture_ownership(next(chunks)) == (1, False)


def test_audio_from_a_new_press_does_not_join_the_previous_utterance():
    live, backend = FakeLive(), FakeBackend("primero", "segundo")
    source = [
        owned(0.2, 0.08, 1, True),
        owned(0.3, 0.16, 2, True),
    ]

    reports = list(listen(source, backend, live, "es", activation=HeldActivation(),
                          endpointer_factory=lambda: ScriptEndpointer(["start", "start"])))

    assert live.finished == ["primero", "segundo"]
    assert len(backend.streams) == 2
    assert [report.transcript for report in reports] == ["primero", "segundo"]
