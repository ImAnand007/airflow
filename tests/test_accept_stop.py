from __future__ import annotations

from runtime.fast import READY
from runtime.live import listen
from test_live import NOTES, Script, make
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
