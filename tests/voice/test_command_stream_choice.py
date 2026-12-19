from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from runtime.hush import StopListener
from runtime.listening import listen
from runtime.phase import LongPhase
from runtime.safety import StopFlag
from transcription.base import Update

QUIET = np.zeros(1280, dtype=np.float32)
LOUD = np.full(1280, 0.2, dtype=np.float32)
SAID = [QUIET] * 2 + [LOUD] * 4 + [QUIET] * 6


class FakeLive:
    def __init__(self) -> None:
        self.measurement = self.pre_snap = None
        self.pointing = SimpleNamespace(begin=lambda origin: None, hear=lambda update: None, end=lambda: None)
        self.ex = SimpleNamespace(stop=StopFlag())
        self.long_running = None
        self.fired = False
        self.submitted = 0
        self.finished: list[str] = []

    def start(self) -> None:
        pass

    def speech_started(self) -> None:
        pass

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def finish(self, command: str, lang: str, t_end: float | None = None) -> SimpleNamespace:
        self.finished.append(command)
        return SimpleNamespace(transcript=command, error="")


class ScriptEndpointer:
    def __init__(self, events: list[str]) -> None:
        self.events, self.speech_end_time = iter(events), None

    def feed(self, chunk: object) -> str | None:
        return next(self.events, None)


class FakeStream:
    def __init__(self, text: str) -> None:
        self.text, self.fed = text, 0

    def feed(self, chunk: object) -> list:
        self.fed += 1
        return []

    def finish(self) -> Update:
        return Update(time=1.0, text=self.text, lang="es")


class StandardBackend:
    def __init__(self, stream: FakeStream) -> None:
        self._stream = stream
        self.streams = 0

    def stream(self) -> FakeStream:
        self.streams += 1
        return self._stream


class CommandBackend(StandardBackend):
    def __init__(self, stream: FakeStream, command_stream: FakeStream) -> None:
        super().__init__(stream)
        self._command_stream = command_stream
        self.command_streams = 0

    def command_stream(self) -> FakeStream:
        self.command_streams += 1
        return self._command_stream


def hear_utterance(backend: StandardBackend) -> tuple[list[str], FakeLive]:
    live = FakeLive()
    reports = list(listen([b"a", b"b"], backend, live, "es", once=True,
                          endpointer_factory=lambda: ScriptEndpointer(["start", "end"])))
    return [report.transcript for report in reports], live


def test_an_ordinary_utterance_uses_the_command_stream_when_present() -> None:
    stream, command_stream = FakeStream("texto normal"), FakeStream("abrí notas")
    backend = CommandBackend(stream, command_stream)

    transcripts, live = hear_utterance(backend)

    assert transcripts == ["abrí notas"]
    assert backend.command_streams == 1 and backend.streams == 0
    assert command_stream.fed == 2 and stream.fed == 0
    assert live.finished == ["abrí notas"]


def test_an_ordinary_utterance_falls_back_to_the_standard_stream() -> None:
    stream = FakeStream("abrí notas")
    backend = StandardBackend(stream)

    transcripts, live = hear_utterance(backend)

    assert transcripts == ["abrí notas"]
    assert backend.streams == 1
    assert stream.fed == 2
    assert live.finished == ["abrí notas"]


def test_the_stop_listener_keeps_using_the_standard_stream() -> None:
    stream, command_stream = FakeStream("pará"), FakeStream("no debería oírse")
    backend, phase, stop = CommandBackend(stream, command_stream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)

    with phase.held():
        for chunk in SAID:
            listener.hear(chunk, None)

    assert stop.is_set()
    assert backend.streams == 1 and backend.command_streams == 0
    assert stream.fed > 0 and command_stream.fed == 0
