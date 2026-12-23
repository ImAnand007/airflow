from __future__ import annotations

import gc
import threading
import weakref
from collections.abc import Iterator
from types import SimpleNamespace

from runtime.audio import CHUNK
from runtime.command_owner import CommandOwner
from runtime.listening import listen
from runtime.phase import LongPhase
from transcription.base import Update


class FakePointing:
    def __init__(self) -> None:
        self.begins = 0
        self.ends = 0

    def begin(self, origin: object) -> None:
        self.begins += 1

    def hear(self, update: object) -> None:
        pass

    def end(self) -> None:
        self.ends += 1


class FakeReport:
    def __init__(self, transcript: str) -> None:
        self.transcript = transcript
        self.error = ""


class FakeLive:
    def __init__(self) -> None:
        self.command_owner = CommandOwner()
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.ex = SimpleNamespace(stop=threading.Event())
        self.long_running = LongPhase()
        self.fired = False
        self.submitted = 0
        self.starts = 0
        self.cancelled = 0
        self.finished: list[str] = []
        self.errors: list[str] = []
        self.endings: list[dict[str, object]] = []

    def start(self) -> None:
        self.starts += 1

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled += 1

    def notify(self, kind: str, **fields: object) -> None:
        if kind == "error":
            self.errors.append(str(fields["message"]))
        elif kind == "state":
            self.endings.append(fields)

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> FakeReport:
        self.finished.append(command)
        return FakeReport(command)


class BrokenLive(FakeLive):
    def finish(self, command: str, lang: str, t_end: float | None = None) -> FakeReport:
        raise RuntimeError("broken")


class FailingStream:
    def feed(self, chunk: object) -> list[Update]:
        raise RuntimeError("decode failed")

    def finish(self) -> Update:
        raise RuntimeError("finish failed")


class RecordingStream:
    def __init__(self, final: str) -> None:
        self.final = final
        self.labels: list[str] = []

    def feed(self, chunk: object) -> list[Update]:
        label = getattr(chunk, "label", None)
        if label is not None:
            self.labels.append(label)
        return []

    def finish(self) -> Update:
        return Update(time=1.0, text=self.final, lang="es", words=[])


class ScriptedBackend:
    def __init__(self, *streams: object) -> None:
        self._streams = list(streams)

    def stream(self) -> object:
        return self._streams.pop(0)


class ScriptedEndpointer:
    quiet_ms, speech_end_time = 0.0, None

    def __init__(self, events: list[str | None]) -> None:
        self._events = iter(events)
        self.in_speech = False
        self.resets = 0

    def feed(self, chunk: object) -> str | None:
        event = next(self._events, None)
        if event == "start" and self.in_speech:
            return None
        if event == "start":
            self.in_speech = True
        elif event == "end":
            self.in_speech = False
        return event

    def close(self) -> str:
        self.in_speech = False
        return "end"

    def reset(self) -> None:
        self.in_speech = False
        self.resets += 1


class WeakChunk:
    def __init__(self, label: str) -> None:
        self.label = label

    def __len__(self) -> int:
        return CHUNK


def test_a_failed_decode_keeps_the_first_error_cancels_once_and_recovers_on_the_next_command() -> None:
    endpointer = ScriptedEndpointer(["start", "start", None, "end"])
    backend = ScriptedBackend(FailingStream(), RecordingStream("open notes"))
    live = FakeLive()

    reports = list(listen([b"a", b"b", b"c", b"d"], backend, live, "es",
                          endpointer_factory=lambda: endpointer))

    assert [report.transcript for report in reports] == ["open notes"]
    assert reports[0].error == ""
    assert endpointer.resets == 1
    assert live.starts == 2
    assert live.cancelled == 1
    assert live.finished == ["open notes"]
    assert live.pointing.begins == 2 and live.pointing.ends == 2
    assert live.errors == ["RuntimeError: decode failed"]


def test_a_spoken_command_that_breaks_ends_as_failed() -> None:
    live = BrokenLive()

    reports = list(listen([b"a", b"b"], ScriptedBackend(RecordingStream("open notes")), live, "es",
                          endpointer_factory=lambda: ScriptedEndpointer(["start", "end"])))

    assert reports == []
    assert live.cancelled == 1
    assert live.endings == [{"value": "idle", "failed": True}]
    assert live.errors == ["RuntimeError: broken"]


def test_the_pre_roll_chunk_is_released_once_it_has_been_fed_to_the_stream() -> None:
    references: list[weakref.ReferenceType] = []
    is_released = False

    def source() -> Iterator[WeakChunk]:
        nonlocal is_released
        for label in ("first", "second"):
            chunk = WeakChunk(label)
            references.append(weakref.ref(chunk))
            yield chunk
        gc.collect()
        is_released = references[0]() is None
        yield WeakChunk("third")

    stream = RecordingStream("")
    backend = ScriptedBackend(stream)
    endpointer = ScriptedEndpointer([None, "start", "end"])

    reports = list(listen(source(), backend, FakeLive(), "es", endpointer_factory=lambda: endpointer))

    assert reports == []
    assert stream.labels == ["first", "second", "third"]
    assert is_released
