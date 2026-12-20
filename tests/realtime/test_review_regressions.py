from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import preferences
from runtime.guide import gate
from runtime.realtime.build import _task_runner
from runtime.realtime.enums import EventKind
from runtime.realtime.pacing import Pacing
from runtime.realtime.schema import RealtimeEvent
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState, outcome_of
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeCloud, FakeParts, saved_mode
from tests.support.live_fakes import FakeExecutor


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


@pytest.mark.parametrize("kind", [EventKind.CLOSED, EventKind.FAILED])
def test_terminal_event_prevents_every_tool_call_in_its_batch(kind: EventKind) -> None:
    call = RealtimeEvent(kind=EventKind.TOOL_CALL, tool="task", call_id="1",
                         arguments={"operation": "delegate", "text": "do work"})
    scene = Scene([call, RealtimeEvent(kind=kind)])

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == []


def test_worker_does_not_submit_in_guide_mode(tmp_path: Path) -> None:
    saved_mode(tmp_path, "guide")
    cloud = FakeCloud(Report(lang="en", transcript="work", finished=True))
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=cloud)
    task = _task_runner(parts)

    task.start("work")
    assert task.wait(2.0)

    assert cloud.calls == []


def test_idle_teardown_does_not_increment_conversation_stop_revision() -> None:
    stop = StopFlag()
    task = DelegatedTask(lambda text: TaskOutcome(TaskState.DONE), stop)

    task.cancel()

    assert stop.revision() == 0


def test_exception_detail_is_not_returned_to_provider() -> None:
    def fail(text: str) -> TaskOutcome:
        raise ValueError("private request and secret credential")

    task = DelegatedTask(fail, StopFlag())
    task.start("work")
    assert task.wait(2.0)

    assert "private request" not in task.status()
    assert "secret credential" not in task.status()


@pytest.mark.parametrize("fields", [{"error": "private request"},
                                    {"refused": True, "note": "private request"},
                                    {"note": "private request"}])
def test_failed_planner_reports_do_not_leak_details(fields: dict[str, object]) -> None:
    report = Report(lang="en", transcript="work", **fields)

    assert "private request" not in outcome_of(report).detail


def test_static_capture_observes_the_minimum_gap() -> None:
    now = [0.0]
    scene = Scene()
    agent = scene.agent()
    agent._pacing = Pacing(1.0, clock=lambda: now[0])
    agent.step(0.0)
    now[0] = 1.0
    agent.step(0.0)
    agent.step(0.0)

    assert scene.captures == 2


def test_absent_capture_observes_the_minimum_gap() -> None:
    scene = Scene()
    scene.take_picture = lambda: None
    agent = scene.agent()

    agent.step(0.0)
    agent.step(0.0)

    assert agent._pacing.is_too_soon()
