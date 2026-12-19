from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import numpy as np

from runtime.audio import CHUNK, stamped
from runtime.holdbuffer import HoldBuffer
from runtime.holdcapture import mark_ownership
from runtime.listening import listen
from runtime.phase import LongPhase
from runtime.safety import StopFlag
from runtime.utterance import RunningCommand
from transcription.base import Update

WAIT = 2.0
LOUD = np.full(CHUNK, 0.2, dtype=np.float32)
QUIET = np.zeros(CHUNK, dtype=np.float32)


def sentence() -> list[np.ndarray]:
    return [LOUD] * 3 + [QUIET] * 7


class FakePointing:
    def begin(self, origin: object) -> None:
        pass

    def hear(self, update: object) -> None:
        pass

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
    def __init__(self, finish_command: Callable[[str, str, float | None], FakeReport] | None = None) -> None:
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.long_running = LongPhase()
        self.ex = FakeExecutor()
        self.fired = False
        self.submitted = 0
        self.finished: list[str] = []
        self.finish_command = finish_command

    def start(self) -> None:
        self.fired, self.submitted = False, 0

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> FakeReport:
        self.finished.append(command)
        if self.finish_command is None:
            return FakeReport(command)
        return self.finish_command(command, lang, t_end)


class FakeStream:
    def __init__(self, final: str) -> None:
        self.final = final

    def feed(self, chunk: object) -> list[Update]:
        return []

    def finish(self) -> Update:
        return Update(time=1.0, text=self.final, lang="es", words=[])


class Sentences:
    def __init__(self, *finals: str) -> None:
        self.finals = list(finals)
        self.streams = 0

    def stream(self) -> FakeStream:
        final = self.finals[min(self.streams, len(self.finals) - 1)]
        self.streams += 1
        return FakeStream(final)


class UnusedBackend:
    def stream(self) -> FakeStream:
        raise AssertionError("no speech stream expected")


class ScriptEndpointer:
    quiet_ms = 0.0
    speech_end_time = None

    def __init__(self, events: list[str | None]) -> None:
        self.events = iter(events)
        self.in_speech = False

    def feed(self, chunk: object) -> str | None:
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


class HeldActivation:
    mode, cancelled, open = "hold", False, True

    def text(self, text: str, lang: str) -> str:
        return text


class SettingStop:
    def __init__(self, stop_flag: StopFlag, stop_on_call: int | None = None) -> None:
        self._stop_flag = stop_flag
        self._stop_on_call = stop_on_call
        self._calls = 0

    def hear(self, chunk: object, is_key_open: bool | None) -> bool:
        self._calls += 1
        if self._calls == self._stop_on_call:
            self._stop_flag.set()
        return False


class ConsumingStop:
    def hear(self, chunk: object, is_key_open: bool | None) -> bool:
        return True


def owned(level: float, captured_at: float, epoch: int, is_held: bool) -> np.ndarray:
    samples = np.full(CHUNK, level, dtype=np.float32)
    return mark_ownership(stamped(samples, captured_at), epoch, is_held)


def heard_chunks(held: HoldBuffer) -> list[object]:
    return [heard[1] for heard in held.heard_in_order()]


def test_a_stop_discards_speech_buffered_during_the_command() -> None:
    long_phase_ready = threading.Event()
    long_phase_started = threading.Event()
    release_command = threading.Event()
    live = FakeLive()

    def finish_command(command: str, lang: str, t_end: float | None) -> FakeReport:
        assert long_phase_ready.wait(WAIT)
        with live.long_running.held():
            long_phase_started.set()
            assert release_command.wait(WAIT)
        return FakeReport(command)

    live.finish_command = finish_command
    backend = Sentences("primero", "pará", "segundo")

    def source() -> Iterator[np.ndarray]:
        yield from sentence()
        yield from sentence()
        long_phase_ready.set()
        assert long_phase_started.wait(WAIT)
        yield from sentence()
        assert live.ex.stop.is_set()
        release_command.set()

    reports = list(listen(source(), backend, live, "es"))

    assert [report.transcript for report in reports] == ["primero"]
    assert live.finished == ["primero"] and backend.streams == 2


def test_a_stop_discards_buffered_audio_before_it_and_keeps_audio_after_it() -> None:
    stop = StopFlag()
    held = HoldBuffer([b"before", b"trigger", b"after"], False, lambda: True)
    listener = SettingStop(stop, stop_on_call=2)

    assert held.read_during_command(listener, stop)
    assert held.read_during_command(listener, stop)
    assert held.read_during_command(listener, stop)

    assert heard_chunks(held) == [b"after"]


def test_audio_arriving_after_a_stop_set_while_waiting_is_kept() -> None:
    stop = StopFlag()
    listener = SettingStop(stop)

    def source() -> Iterator[bytes]:
        yield b"before"
        stop.set()
        yield b"after"

    held = HoldBuffer(source(), False, lambda: True)

    assert held.read_during_command(listener, stop)
    assert held.read_during_command(listener, stop)

    assert heard_chunks(held) == [b"after"]


def test_audio_consumed_for_stop_detection_is_never_buffered() -> None:
    held = HoldBuffer([b"consumed"], False, lambda: True)

    assert held.read_during_command(ConsumingStop(), StopFlag())

    assert heard_chunks(held) == []


def test_a_stop_set_at_the_end_of_the_source_still_discards_buffered_audio() -> None:
    read_finished = threading.Event()
    live = FakeLive()

    def finish_command(command: str, lang: str, t_end: float | None) -> FakeReport:
        assert read_finished.wait(WAIT)
        live.ex.stop.set()
        return FakeReport(command)

    live.finish_command = finish_command

    def source() -> Iterator[bytes]:
        yield b"before"
        read_finished.set()

    held = HoldBuffer(source(), False, lambda: True)
    RunningCommand(live, held, UnusedBackend()).finish("primero", "es", None)

    assert heard_chunks(held) == []


def test_fast_consecutive_hold_epochs_are_kept_when_no_stop_happened() -> None:
    gate = threading.Event()
    live = FakeLive()

    def finish_command(command: str, lang: str, t_end: float | None) -> FakeReport:
        assert gate.wait(WAIT)
        return FakeReport(command)

    live.finish_command = finish_command
    backend = Sentences("primero", "segundo")

    def source() -> Iterator[np.ndarray]:
        yield owned(0.2, 0.08, 1, True)
        yield owned(0.2, 0.16, 2, True)
        yield owned(0.2, 0.24, 2, True)
        yield owned(0.1, 0.32, 2, False)
        gate.set()

    reports = list(listen(source(), backend, live, "es", activation=HeldActivation(),
                          endpointer_factory=lambda: ScriptEndpointer(["start", "start"])))

    assert [report.transcript for report in reports] == ["primero", "segundo"]
    assert live.finished == ["primero", "segundo"]
