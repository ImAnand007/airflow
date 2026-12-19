from __future__ import annotations

import numpy as np

from runtime.activation import Activation, HoldKey, Settings
from runtime.audio import CHUNK, stamped
from runtime.heldmic import HeldMic, capture_ownership, capture_press, mark_ownership
from runtime.listening import listen
from runtime.phase import LongPhase
from runtime.safety import StopFlag

OPTION_MASK = 0x80000
FIRST_LEVEL = 0.2
SECOND_LEVEL = 0.3
TRANSCRIPTS = {FIRST_LEVEL: "primero", SECOND_LEVEL: "segundo"}


class FakePointing:
    def __init__(self) -> None:
        self.origins, self.updates = [], []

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
        self.transcript, self.error = transcript, ""


class RecordingLive:
    def __init__(self, fires_on_update: bool = False) -> None:
        self.measurement, self.pre_snap = None, None
        self.pointing, self.long_running, self.ex = FakePointing(), LongPhase(), FakeExecutor()
        self.fires_on_update = fires_on_update
        self.fired, self.submitted = False, 0
        self.started, self.cancelled = 0, 0
        self.finished, self.updates, self.events = [], [], []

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
        self.updates.append(text)
        if self.fires_on_update:
            self.fired = True

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end=None) -> FakeReport:
        self.finished.append(command)
        return FakeReport(command)


class FakeUpdate:
    def __init__(self, text: str) -> None:
        self.text, self.lang, self.words = text, "es", []


class FakeStream:
    def __init__(self, transcripts: dict[float, str], partial: str | None, partial_after: int) -> None:
        self.transcripts, self.partial, self.partial_after = transcripts, partial, partial_after
        self.fed = []

    def feed(self, chunk) -> list:
        self.fed.append(chunk.copy())
        if self.partial is not None and len(self.fed) > self.partial_after:
            return [FakeUpdate(self.partial)]
        return []

    def finish(self) -> FakeUpdate:
        level = max((round(float(chunk.max()), 1) for chunk in self.fed), default=0.0)
        return FakeUpdate(self.transcripts.get(level, ""))


class FakeBackend:
    def __init__(self, transcripts: dict[float, str], partial: str | None = None, partial_after: int = 1) -> None:
        self.transcripts, self.partial, self.partial_after = transcripts, partial, partial_after
        self.streams = []

    def stream(self) -> FakeStream:
        stream = FakeStream(self.transcripts, self.partial, self.partial_after)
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


class FakeInput:
    def __init__(self, capture) -> None:
        self.capture = capture

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def close(self) -> None:
        pass


def held_activation() -> tuple[HoldKey, Activation]:
    key = HoldKey("right_option")
    return key, Activation(Settings(mode="hold"), key=key)


def press(key: HoldKey):
    key.handle("flags", key.keycode, OPTION_MASK)
    return key.current_press


def release(key: HoldKey) -> None:
    key.handle("flags", key.keycode, 0)


def chord(key: HoldKey) -> None:
    key.handle("down", 8, OPTION_MASK)


def owned(epoch: int, press_state, is_open: bool, level: float) -> object:
    samples = np.full(CHUNK, level, dtype=np.float32)
    return mark_ownership(stamped(samples, 42.0), epoch, is_open, press_state)


def test_a_cancelled_hold_never_runs_after_the_next_press_resets_the_chord():
    key, activation = held_activation()
    first = press(key)
    chord(key)
    release(key)
    second = press(key)
    release(key)

    assert first.cancelled and not second.cancelled and activation.cancelled is False

    live, backend = RecordingLive(), FakeBackend(TRANSCRIPTS)
    source = [owned(1, first, True, FIRST_LEVEL), owned(2, second, True, SECOND_LEVEL),
              owned(2, second, False, 0.0)]
    reports = list(listen(source, backend, live, "es", activation=activation,
                          endpointer_factory=lambda: ScriptEndpointer(["start", None])))

    assert [report.transcript for report in reports] == ["segundo"]
    assert live.finished == ["segundo"] and live.started == 1 and live.updates == []
    assert len(backend.streams) == 1


def test_a_chord_during_a_held_utterance_cancels_it_before_any_partial_action():
    key, activation = held_activation()
    first = press(key)
    live = RecordingLive(fires_on_update=True)
    backend = FakeBackend(TRANSCRIPTS, partial="abrí notas", partial_after=1)

    def source():
        yield owned(1, first, True, FIRST_LEVEL)
        chord(key)
        release(key)
        second = press(key)
        yield owned(2, second, True, SECOND_LEVEL)
        release(key)
        yield owned(2, second, False, 0.0)

    reports = list(listen(source(), backend, live, "es", activation=activation,
                          endpointer_factory=lambda: ScriptEndpointer(["start", "start", None])))

    assert [report.transcript for report in reports] == ["segundo"]
    assert live.finished == ["segundo"] and live.cancelled == 1 and live.updates == []
    assert len(backend.streams[0].fed) == 1 and first.cancelled and activation.cancelled is False


def test_a_cancelled_hold_that_already_fired_is_cancelled_not_finished():
    key, activation = held_activation()
    first = press(key)
    live = RecordingLive(fires_on_update=True)
    backend = FakeBackend(TRANSCRIPTS, partial="abrí notas", partial_after=0)

    def source():
        yield owned(1, first, True, FIRST_LEVEL)
        chord(key)
        release(key)
        press(key)
        yield owned(1, first, True, FIRST_LEVEL)

    reports = list(listen(source(), backend, live, "es", activation=activation,
                          endpointer_factory=lambda: ScriptEndpointer(["start"])))

    assert reports == [] and live.finished == [] and live.cancelled == 1
    assert first.cancelled and activation.cancelled is False


def test_two_normal_consecutive_holds_both_complete_in_order():
    key, activation = held_activation()
    first = press(key)
    release(key)
    second = press(key)
    release(key)
    live, backend = RecordingLive(), FakeBackend(TRANSCRIPTS)
    source = [
        owned(1, first, True, FIRST_LEVEL),
        owned(1, first, False, 0.0),
        owned(2, second, True, SECOND_LEVEL),
        owned(2, second, False, 0.0),
    ]

    reports = list(listen(source, backend, live, "es", activation=activation,
                          endpointer_factory=lambda: ScriptEndpointer(["start", None, "start", None])))

    assert [report.transcript for report in reports] == ["primero", "segundo"]
    assert live.finished == ["primero", "segundo"] and live.started == 2 and live.cancelled == 0


def test_the_held_microphone_scopes_each_capture_to_its_own_press():
    key, activation = held_activation()
    inputs = []

    def open_input(capture):
        inputs.append(FakeInput(capture))
        return inputs[-1]

    microphone = HeldMic(activation, open_input=open_input, clock=lambda: 42.0)
    with microphone as source:
        chunks = iter(source)
        first = press(key)
        inputs[0].capture(np.full(CHUNK, 0.5, dtype=np.float32))
        next(chunks)
        captured_first = next(chunks)
        assert capture_ownership(captured_first) == (1, True)
        assert capture_press(captured_first) is first

        chord(key)
        release(key)
        second = press(key)
        inputs[0].capture(np.full(CHUNK, 0.25, dtype=np.float32))
        for _ in range(10):
            captured_second = next(chunks)
            if captured_second.any():
                break
        release(key)

        assert capture_ownership(captured_second) == (2, True)
        assert capture_press(captured_second) is second
        assert capture_press(captured_first) is first and first.cancelled and not second.cancelled
