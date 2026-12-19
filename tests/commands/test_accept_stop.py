from __future__ import annotations

from runtime.fast import READY
from runtime.live import listen
from tests.support.live_audio import NOTES, Script
from tests.support.live_fakes import make
from transcription.base import Update


class BlankFinalStream:
    def __init__(self) -> None:
        self.feeds = 0

    def feed(self, chunk: object) -> list[Update]:
        self.feeds += 1
        if self.feeds <= 2:
            return [Update(time=1.0, text="open notes and", lang="en", words=[("and", 0.99)])]

        return [Update(time=1.0, text="", lang="en", words=[])]

    def finish(self) -> Update:
        return Update(time=1.0, text="", lang="en", words=[])


class SingleStreamBackend:
    def stream(self) -> BlankFinalStream:
        return BlankFinalStream()


class RecordingStop:
    def __init__(self, is_set: bool) -> None:
        self._is_set = is_set
        self.clear_calls = 0

    def set(self) -> None:
        self._is_set = True

    def clear(self) -> None:
        self.clear_calls += 1
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set


def test_a_halted_service_does_not_clear_a_previous_stop() -> None:
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    live, executor, _ = make(table)
    live.speech_started = lambda: None
    stop = RecordingStop(is_set=True)
    executor.stop = stop

    reports = list(listen([b"x", b"y", b"z"], SingleStreamBackend(), live, "en", once=True,
                          should_stop=lambda: True,
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert reports == [] and executor.ran == []
    assert stop.clear_calls == 0 and stop.is_set()


def test_a_service_stop_during_live_start_stays_set_and_prevents_execution() -> None:
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    live, executor, _ = make(table)
    live.speech_started = lambda: None
    stopping = False

    def stop_service() -> None:
        nonlocal stopping
        stopping = True
        executor.stop.set()

    live.refresh_planner = stop_service
    reports = list(listen([b"x", b"y", b"z"], SingleStreamBackend(), live, "en", once=True,
                          should_stop=lambda: stopping,
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert reports == [] and executor.ran == [] and executor.stop.is_set()


def test_a_stop_from_the_previous_command_is_cleared_when_the_next_utterance_starts() -> None:
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    live, executor, _ = make(table)
    live.speech_started = lambda: None
    executor.stop.set()

    reports = list(listen([b"x", b"y", b"z"], SingleStreamBackend(), live, "en", once=True,
                          should_stop=lambda: False,
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert len(reports) == 1 and executor.ran == [NOTES] and not executor.stop.is_set()
