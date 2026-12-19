from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.executor import DONE
from runtime.fast import READY
from runtime.live import LiveCommand, LiveReport, _Run
from runtime.live_types import _ActionResult
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.live_fakes import screen as screen

TEACH = "cuando digo calendario abrí google calendar"
FORGET = "olvidate de calendario"
LINE = 'open_url "https://calendar.google.com"'


class FakeMemory:
    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self.teaches: list[str] = []
        self.forgets: list[tuple[str, str]] = []
        self.uses: list[tuple[str, str]] = []

    def teach(self, text: str, code: str, resolver: Callable[[str, str], str | None]) -> str | None:
        self.teaches.append(text)
        line = resolver("google calendar", code)
        if line is None:
            return None
        self.aliases["calendario"] = line
        return line

    def forget(self, name: str, code: str) -> bool:
        self.forgets.append((name, code))
        return self.aliases.pop(name, None) is not None

    def note_use(self, name: str, code: str) -> None:
        self.uses.append((name, code))


class LessonRouter(FakeRouter):
    def __init__(self, table: dict | None = None) -> None:
        super().__init__(table or {})
        self._memory: FakeMemory | None = None
        self.on_resolve: Callable[[], None] | None = None
        self.on_language: Callable[[], None] | None = None

    def resolve(self, words: str, code: str) -> str | None:
        if self.on_resolve is not None:
            self.on_resolve()
        return LINE

    def language(self, text: str, code: str) -> str:
        if self.on_language is not None:
            self.on_language()
        return code


class StopOnSecondCheck:
    def __init__(self) -> None:
        self.checks = 0

    def is_set(self) -> bool:
        self.checks += 1
        return self.checks > 1


@pytest.fixture
def lesson():
    commands = []

    def build(table=None, on_resolve=None, on_language=None, on_event=None):
        executor, session = FakeExecutor(), FakeSession()
        router = LessonRouter(table)
        memory = FakeMemory()
        router._memory = memory
        router.on_resolve = on_resolve
        router.on_language = on_language
        command = LiveCommand(session, executor, router=router, log=lambda *_: None, on_event=on_event)
        commands.append(command)
        return command, executor, memory, router

    yield build
    for command in commands:
        command.close()


def done_action(line: str) -> dict:
    return {"line": line, "status": DONE, "risk": None, "t": 0.0}


def test_a_stop_prevents_teaching_and_later_actions(lesson):
    table = {TEACH: [(0, "open", READY, 'open_app "Notes"', "open notes")]}
    events = []
    lc, ex, memory, _ = lesson(table, on_event=lambda kind, data: events.append((kind, data)))
    lc._button_document = object()
    ex.stop.set()

    rep = lc.finish(TEACH, "es")

    assert memory.teaches == [] and memory.aliases == {}
    assert ex.ran == [] and rep.actions == [] and lc.last_run is None
    assert rep.finished and lc._button_document is None
    assert events[-1] == ("state", {"value": "idle"})


def test_a_stop_prevents_forgetting(lesson):
    lc, ex, memory, _ = lesson()
    memory.aliases["calendario"] = LINE
    ex.stop.set()

    rep = lc.finish(FORGET, "es")

    assert memory.forgets == [] and memory.aliases == {"calendario": LINE}
    assert rep.actions == [] and ex.ran == []


def test_a_stop_during_teaching_validation_prevents_teaching(lesson):
    lc, ex, memory, router = lesson()
    router.on_resolve = ex.stop.set

    rep = lc.finish(TEACH, "es")

    assert memory.teaches == [TEACH] and memory.aliases == {}
    assert rep.actions == [] and ex.ran == []


def test_a_stop_during_forget_validation_prevents_forgetting(lesson):
    lc, ex, memory, router = lesson()
    memory.aliases["calendario"] = LINE
    router.on_language = ex.stop.set

    lc.finish(FORGET, "es")

    assert memory.forgets == [] and memory.aliases == {"calendario": LINE}


def test_a_stop_prevents_counting_a_memory_use(lesson):
    lc, ex, memory, _ = lesson()
    memory.aliases["calendario"] = LINE
    lc.remembered = {0: "calendario"}
    lc.fired = {0: LINE}
    lc.fired_text = {0: "abrí calendario"}
    lc.results = [_ActionResult(LINE, DONE, "", None, 0.0, 1.0)]
    ex.stop.set()

    lc._count_uses("es")

    assert memory.uses == []


def test_a_stop_during_count_validation_does_not_count_a_memory_use(lesson):
    lc, ex, memory, router = lesson()
    memory.aliases["calendario"] = LINE
    lc.remembered = {0: "calendario"}
    lc.fired = {0: LINE}
    lc.fired_text = {0: "abrí calendario"}
    lc.results = [_ActionResult(LINE, DONE, "", None, 0.0, 1.0)]
    router.on_language = ex.stop.set

    lc._count_uses("es")

    assert memory.uses == []


def test_a_stop_prevents_recording_a_repeatable_run(lesson):
    lc, ex, _, _ = lesson()
    rep = LiveReport(lang="es", transcript="abrí calendario", actions=[done_action(LINE)])
    ex.stop.set()

    lc._remember_run(rep, complete=True)

    assert lc.last_run is None


def test_a_stop_during_run_validation_clears_the_last_run(lesson):
    lc, ex, _, _ = lesson()
    rep = LiveReport(lang="es", transcript="abrí calendario", actions=[done_action(LINE)])
    stopper = StopOnSecondCheck()
    ex.stop = stopper
    lc.last_run = _Run(("scroll down",), 0.0, False, True, "com.apple.Notes")

    lc._remember_run(rep, complete=True)

    assert lc.last_run is None and stopper.checks == 2
