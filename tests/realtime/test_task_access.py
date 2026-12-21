from __future__ import annotations

import pytest

from runtime.guide import gate
from runtime.judge.schema import Answer
from runtime.recall import access
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _task_runner
from runtime.realtime.enums import EventKind
from runtime.realtime.schema import RealtimeEvent
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState, run_as_task
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeParts
from tests.support.live_fakes import FakeExecutor


class RecordingJudge:
    def __init__(self, raises: bool = False) -> None:
        self.raises = raises
        self.trusted_flags: list[bool] = []

    def decide(self, questions, evidence, timeout_in_seconds) -> list[Answer]:
        self.trusted_flags.append(access.trusted())
        if self.raises:
            raise ValueError("bad question")

        return [Answer(name=question.name, probability=0.9) for question in questions]


class RecordingCloud:
    def __init__(self) -> None:
        self.trusted_flags: list[bool] = []

    def handle(self, text: str, lang: str, *, max_rounds: object = None) -> Report:
        self.trusted_flags.append(access.trusted())
        return Report(lang=lang, transcript=text, finished=True)


def test_a_delegated_task_runs_untrusted_on_its_worker_thread() -> None:
    trusted_flags: list[bool] = []

    def run(text: str) -> TaskOutcome:
        trusted_flags.append(access.trusted())
        return TaskOutcome(TaskState.DONE)

    task = DelegatedTask(run, StopFlag())

    task.start("work")

    assert task.wait(2.0)
    assert trusted_flags == [False]
    assert access.trusted() is True


def test_run_as_task_runs_the_planner_untrusted() -> None:
    trusted_flags: list[bool] = []

    class Session:
        def handle(self, text: str, language: str, max_rounds=None) -> Report:
            trusted_flags.append(access.trusted())
            return Report(lang=language, transcript=text, finished=True)

    outcome = run_as_task(Session(), "work", "en")

    assert outcome.state == TaskState.DONE
    assert trusted_flags == [False]
    assert access.trusted() is True


def test_run_as_task_resets_untrusted_after_a_planner_error() -> None:
    class Session:
        def handle(self, text: str, language: str, max_rounds=None) -> Report:
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        run_as_task(Session(), "work", "en")

    assert access.trusted() is True


def test_the_realtime_task_runner_delegates_untrusted() -> None:
    cloud = RecordingCloud()
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=cloud)

    task = _task_runner(parts)
    task.start("work")

    assert task.wait(2.0)
    assert cloud.trusted_flags == [False]
    assert access.trusted() is True


def test_a_realtime_act_tool_runs_untrusted() -> None:
    event = RealtimeEvent(kind=EventKind.TOOL_CALL, tool="act", arguments={"lines": ["press #1"]},
                          call_id="act")
    scene = Scene([event])
    trusted_flags: list[bool] = []
    scene.executor.on_run = lambda: trusted_flags.append(access.trusted())

    LiveAgent(scene.backend, scene.deps()).step(0.0)

    assert trusted_flags == [False]
    assert access.trusted() is True


def test_a_realtime_check_tool_asks_the_judge_untrusted() -> None:
    event = RealtimeEvent(kind=EventKind.TOOL_CALL, tool="check", arguments={"question": "is it open"},
                          call_id="check")
    scene = Scene([event])
    judge = RecordingJudge()
    scene.judge = judge

    LiveAgent(scene.backend, scene.deps()).step(0.0)

    assert judge.trusted_flags == [False]
    assert scene.backend.answers == [("check", "yes")]
    assert access.trusted() is True


def test_a_realtime_check_tool_resets_untrusted_after_a_judge_error() -> None:
    event = RealtimeEvent(kind=EventKind.TOOL_CALL, tool="check", arguments={"question": "is it open"},
                          call_id="check")
    scene = Scene([event])
    judge = RecordingJudge(raises=True)
    scene.judge = judge

    LiveAgent(scene.backend, scene.deps()).step(0.0)

    assert judge.trusted_flags == [False]
    assert scene.backend.answers[0][0] == "check"
    assert scene.backend.answers[0][1].startswith("failed:")
    assert access.trusted() is True
