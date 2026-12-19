from __future__ import annotations

import threading
from types import SimpleNamespace

from runtime.audio_stop import authorize_stop, capture_stop
from runtime.holdbuffer import HoldBuffer
from runtime.listening import listen
from runtime.phase import LongPhase
from transcription.base import Update

WAIT = 2.0


class RevisionStop:
    def __init__(self) -> None:
        self._is_set = False
        self._revision = 0
        self.clears = 0

    def set(self) -> None:
        self._revision += 1
        self._is_set = True

    def clear(self) -> None:
        self.clears += 1
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set

    def revision(self) -> int:
        return self._revision

    def clear_if_current(self, revision: int) -> bool:
        if revision != self._revision:
            return False

        self._is_set = False
        return True


class EventStop:
    def __init__(self) -> None:
        self._is_set = False
        self.clears = 0

    def set(self) -> None:
        self._is_set = True

    def clear(self) -> None:
        self.clears += 1
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set


class FakePointing:
    def begin(self, origin: object) -> None:
        pass

    def hear(self, update: object) -> None:
        pass

    def end(self) -> None:
        pass


class FakeReport:
    def __init__(self, transcript: str) -> None:
        self.transcript = transcript
        self.error = ""


class FakeLive:
    def __init__(self, stop: object, finish_command=None) -> None:
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.long_running = LongPhase()
        self.ex = SimpleNamespace(stop=stop)
        self.fired = False
        self.submitted = 0
        self.starts = 0
        self.cancelled = 0
        self.finished: list[str] = []
        self.finish_command = finish_command

    def start(self) -> None:
        self.starts += 1
        self.fired, self.submitted = False, 0

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled += 1

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> FakeReport:
        self.finished.append(command)
        if self.finish_command is not None:
            return self.finish_command(command, lang, t_end)
        return FakeReport(command)


class FakeStream:
    def __init__(self, final: str, partial_on_feed: int | None = None, partial: str = "") -> None:
        self.final = final
        self.partial_on_feed = partial_on_feed
        self.partial = partial
        self.feeds = 0

    def feed(self, chunk: object) -> list[Update]:
        self.feeds += 1
        if self.feeds == self.partial_on_feed:
            return [Update(time=1.0, text=self.partial, lang="es", words=[])]
        return []

    def finish(self) -> Update:
        return Update(time=1.0, text=self.final, lang="es", words=[])


class Sentences:
    def __init__(self, *finals: str, partial_on_feed: int | None = None, partial: str = "") -> None:
        self.finals = list(finals)
        self.partial_on_feed = partial_on_feed
        self.partial = partial
        self.streams = 0

    def stream(self) -> FakeStream:
        final = self.finals[min(self.streams, len(self.finals) - 1)]
        self.streams += 1
        return FakeStream(final, self.partial_on_feed, self.partial)


class Script:
    quiet_ms, speech_end_time = 0.0, None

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


class WakeActivation:
    mode, open, cancelled = "wake", True, False

    def text(self, text: str, lang: str) -> str | None:
        return text[4:].strip() if text.lower().startswith("che ") else None


class HoldActivation:
    mode, cancelled = "hold", False

    def __init__(self, states: list[bool]) -> None:
        self.states = iter(states)
        self.now = False

    @property
    def open(self) -> bool:
        self.now = next(self.states, self.now)
        return self.now

    def text(self, text: str, lang: str) -> str:
        return text


class NeverStop:
    def hear(self, chunk: object, is_key_open: bool | None) -> bool:
        return False


def heard_chunks(held: HoldBuffer) -> list[object]:
    return [heard[1] for heard in held.heard_in_order()]


def test_a_stop_during_a_wake_stream_before_accept_vetoes_the_command() -> None:
    stop = RevisionStop()
    live = FakeLive(stop)
    backend = Sentences("abrí notas", partial_on_feed=2, partial="che abrí notas")

    def source():
        yield b"a"
        stop.set()
        yield b"b"

    reports = list(listen(source(), backend, live, "es", activation=WakeActivation(),
                          endpointer_factory=lambda: Script(["start", None])))

    assert reports == [] and live.starts == 0 and live.finished == []
    assert stop.is_set() and stop.clears == 0


def test_a_stop_after_audio_is_held_back_before_replay_vetoes_the_command() -> None:
    stop = RevisionStop()
    release_command = threading.Event()

    def finish_command(command: str, lang: str, t_end: float | None) -> FakeReport:
        assert release_command.wait(WAIT)
        return FakeReport(command)

    live = FakeLive(stop, finish_command)
    backend = Sentences("primero", "segundo")

    def source():
        yield from (b"a", b"b", b"c", b"d")
        release_command.set()

    listener = listen(source(), backend, live, "es",
                      endpointer_factory=lambda: Script(["start", "end", "start", "end"]))
    first = next(listener)
    stop.set()

    assert first.transcript == "primero"
    assert list(listener) == [] and live.finished == ["primero"]
    assert stop.is_set() and stop.clears == 0


def test_a_new_hold_press_after_a_stop_is_accepted() -> None:
    stop = RevisionStop()
    live = FakeLive(stop)
    backend = Sentences("primero", "segundo")
    activation = HoldActivation([True, False, True, False])

    def source():
        yield b"a"
        yield b"b"
        stop.set()
        yield b"c"
        yield b"d"

    reports = list(listen(source(), backend, live, "es", activation=activation,
                          endpointer_factory=lambda: Script(["start", "end", "start", "end"])))

    assert [report.transcript for report in reports] == ["primero", "segundo"]
    assert live.finished == ["primero", "segundo"] and live.starts == 2
    assert not stop.is_set()


def test_a_second_stop_while_stopped_discards_audio_buffered_before_replay() -> None:
    stop = RevisionStop()
    held = HoldBuffer([b"before", b"stranger", b"after"], False, lambda: True)

    assert held.read_during_command(NeverStop(), stop)
    stop.set()
    assert held.read_during_command(NeverStop(), stop)
    stop.set()
    assert held.read_during_command(NeverStop(), stop)

    assert heard_chunks(held) == [b"after"]


def test_an_event_stop_without_revisions_vetoes_a_new_stop_after_capture() -> None:
    stop = EventStop()
    mark = capture_stop(stop)
    stop.set()

    assert not authorize_stop(stop, mark)
    assert stop.is_set() and stop.clears == 0


def test_an_event_stop_without_revisions_clears_a_stop_from_before_capture() -> None:
    stop = EventStop()
    stop.set()
    mark = capture_stop(stop)

    assert authorize_stop(stop, mark)
    assert not stop.is_set() and stop.clears == 1
