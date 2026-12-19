from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import host
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import DONE, Result
from runtime.fast import Step
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report


class RecordingExecutor:
    def __init__(self) -> None:
        self.stop = StopFlag()
        self.dry_run = False
        self.last_opened = "/Applications/Notes.app"
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        line = action.line()
        self.ran.append(line)
        return Result(DONE, line)

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        return False


class StoppingExecutor(RecordingExecutor):
    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        line = action.line()
        self.ran.append(line)
        if line == "scroll down":
            self.stop.set()
        return Result(DONE, line)


class StoppingFrontReader:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop

    def front(self) -> dict:
        self.stop.set()
        return {}


class StoppingPumpReader:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop
        self.pumps: list[float] = []

    def pump(self, seconds: float) -> None:
        self.pumps.append(seconds)
        self.stop.set()


class FakeSession:
    def __init__(self, reader: object) -> None:
        self.reader = reader
        self.calls: list[str] = []

    def handle(self, transcript: str, lang: str, *arguments: object, **keywords: object) -> Report:
        self.calls.append(transcript)
        return Report(lang=lang, transcript=transcript)


class StoppingAppsHost:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop
        self.launched: list[str] = []

    @property
    def apps(self) -> object:
        self.stop.set()
        return self

    def launch(self, path: str) -> bool:
        self.launched.append(path)
        return True


@pytest.fixture
def restore_host() -> Iterator[None]:
    yield
    host.set_host(None)


def minimal_command(executor: RecordingExecutor, session: object) -> LiveCommand:
    command = LiveCommand.__new__(LiveCommand)
    command.ex = executor
    command.session = session
    return command


def test_a_search_is_not_sent_when_the_command_stops_during_the_snapshot() -> None:
    executor = RecordingExecutor()
    command = minimal_command(executor, FakeSession(StoppingFrontReader(executor.stop)))
    step = Step(0, "search", "search", None, "buscar notas")
    report = Report(lang="en", transcript="buscar notas")
    report.actions = [{"line": 'type #2 "notas"', "status": DONE, "detail": "", "fallback": None,
                       "risk": None, "ms": 1.0, "t": 0.0}]

    command._send_search(step, report, "en")

    assert executor.ran == []


def test_page_search_does_not_ask_the_brain_after_a_stop_during_the_scroll_pump() -> None:
    executor = RecordingExecutor()
    session = FakeSession(StoppingPumpReader(executor.stop))
    command = minimal_command(executor, session)
    step = Step(0, "search", "brain", None, "buscar notas")
    first = Report(lang="en", transcript="buscar notas")

    result = command._search_below(step, first, "en", 0.0, [], ())

    assert session.calls == []
    assert result is first
    assert executor.ran == ["scroll down"]


def test_page_search_does_not_pump_or_ask_the_brain_after_a_stop_during_the_scroll() -> None:
    executor = StoppingExecutor()
    reader = StoppingPumpReader(executor.stop)
    session = FakeSession(reader)
    command = minimal_command(executor, session)
    step = Step(0, "search", "brain", None, "buscar notas")
    first = Report(lang="en", transcript="buscar notas")

    command._search_below(step, first, "en", 0.0, [], ())

    assert reader.pumps == []
    assert session.calls == []
    assert executor.ran == ["scroll down"]


def test_front_retry_does_not_launch_after_a_stop_while_the_host_is_resolved(restore_host: None) -> None:
    executor = RecordingExecutor()
    fake_host = StoppingAppsHost(executor.stop)
    host.set_host(fake_host)
    command = minimal_command(executor, FakeSession(object()))
    command.fired = {0: 'open_app "Notes"'}
    command.halted = ""
    command.refused = False

    command._ensure_front()

    assert fake_host.launched == []
