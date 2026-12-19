from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import Report


class FakePlanner:
    cloud = True

    def __init__(self, reply: str = "done") -> None:
        self.reply = reply
        self.transcripts: list[str] = []
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.transcripts.append(transcript)
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.reply)


class LocalPlanner(FakePlanner):
    cloud = False


class Reader:
    def pump(self, seconds: float) -> None:
        pass


class RecordingExecutor:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())

        return Result(DONE, action.line())


class CapturedSession(Session):
    def __init__(self, brain: FakePlanner, executor: RecordingExecutor, reader: Reader) -> None:
        super().__init__(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self.written: list[Report] = []

    def _write(self, report: Report) -> None:
        self.written.append(report)


def snapshot() -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1},
                    elements=[Element(1, "AXButton", "button", "Ok", handle="h")])


def session_for(brain: FakePlanner) -> tuple[CapturedSession, RecordingExecutor]:
    executor = RecordingExecutor()

    return CapturedSession(brain, executor, Reader()), executor


@pytest.mark.parametrize(("transcript", "lang"), [
    ("the password is hunter2", "en"),
    ("la contraseña es hunter2", "es"),
])
def test_a_cloud_request_with_a_raw_spoken_secret_is_refused_before_planning(
    transcript: str, lang: str
) -> None:
    brain = FakePlanner()
    session, executor = session_for(brain)

    report = session.handle(transcript, lang, first_snap=snapshot())

    assert brain.transcripts == []
    assert executor.ran == []
    assert report.stopped and not report.finished and report.actions == []
    assert report.error and report.note == report.error
    assert "hunter2" not in str(report.__dict__)
    assert report.transcript.endswith("{secret.1}")
    assert session.written == [report]


def test_a_first_plan_does_not_run_for_a_cloud_request_with_a_raw_secret() -> None:
    brain = FakePlanner()
    session, executor = session_for(brain)
    snap = snapshot()

    report = session.handle("the password is hunter2", "en", first_snap=snap,
                            first_plan=parse('open_app "Notes"\ndone'))

    assert brain.transcripts == []
    assert executor.ran == []
    assert report.stopped and report.error and report.actions == []
    assert "hunter2" not in str(report.__dict__)


def test_a_mixed_placeholder_and_raw_secret_still_fails_closed() -> None:
    brain = FakePlanner()
    session, executor = session_for(brain)

    report = session.handle("the password is {secret.1} and the pin is 4321", "en", first_snap=snapshot())

    assert brain.transcripts == []
    assert executor.ran == []
    assert report.stopped and report.error
    assert "4321" not in str(report.__dict__)


@pytest.mark.parametrize(("transcript", "lang"), [
    ("the password is {secret.1}", "en"),
    ("la contraseña es {secret.1}", "es"),
    ("the password is {secret.2}", "en"),
])
def test_masked_placeholders_reach_the_cloud_planner_unchanged(
    transcript: str, lang: str
) -> None:
    brain = FakePlanner()
    session, executor = session_for(brain)

    report = session.handle(transcript, lang, first_snap=snapshot())

    assert brain.transcripts == [transcript]
    assert executor.ran == []
    assert report.transcript == transcript
    assert report.finished and not report.error


def test_a_local_request_keeps_its_raw_words() -> None:
    brain = LocalPlanner()
    session, executor = session_for(brain)
    transcript = "the password is hunter2"

    report = session.handle(transcript, "en", first_snap=snapshot())

    assert brain.transcripts == [transcript]
    assert report.transcript == transcript
    assert report.finished and not report.error
