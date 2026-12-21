from __future__ import annotations

import threading
import time
from dataclasses import replace

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.result import DONE, Result
from runtime.stopflag import StopFlag
from runtime.realtime.worker import MAXIMUM_PENDING_JOBS
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import tool_call
from tests.realtime.test_runner_worker import QueueMicrophone, wait_until


class SlowExecutor:
    def __init__(self) -> None:
        self.actions: list[str] = []
        self.entered = threading.Event()
        self.release = threading.Event()

    def run(self, action) -> Result:
        self.actions.append(action.line())
        self.entered.set()
        self.release.wait(2.0)
        self.cancelled = self.stop.is_set()
        return Result(DONE, action.line())


def start_live(events) -> tuple[ConversationRunner, FakeBackend, Scene, SlowExecutor, StopFlag]:
    scene = Scene()
    executor = SlowExecutor()
    scene.executor = executor
    backend = FakeBackend(events)
    stop = StopFlag()
    executor.stop = stop
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop))
    runner = ConversationRunner(tap, agent, QueueMicrophone(), time.monotonic, stop, scene.task)
    runner.start()

    return runner, backend, scene, executor, stop


def test_busy_delegation_is_refused_while_an_action_is_running() -> None:
    runner, backend, scene, executor, stop = start_live(
        [tool_call("act", {"lines": ["press #1"]}, "act")])
    assert executor.entered.wait(1.0)
    backend.queue([RealtimeEvent(kind=EventKind.TOOL_CALL, tool="task", call_id="task",
                                 arguments={"operation": "delegate", "text": "book a table"})])
    assert wait_until(lambda: any(call_id == "task" for call_id, _ in backend.answers))

    try:
        assert scene.task.started == []
        assert dict(backend.answers)["task"].startswith("failed")
    finally:
        executor.release.set()
        stop.set()
        assert runner.wait(2.0)


def test_the_worker_queue_is_bounded_and_answers_the_overflow() -> None:
    runner, backend, scene, executor, stop = start_live(
        [tool_call("act", {"lines": ["press #1"]}, "first")])
    assert executor.entered.wait(1.0)
    calls = [tool_call("act", {"lines": [f"press #{index}"]}, f"c{index}") for index in range(12)]
    backend.queue(calls)
    assert wait_until(lambda: len(backend.answers) >= 8)

    try:
        assert len(executor.actions) == 1
        assert any(result != "done" for call_id, result in backend.answers)
        executor.release.set()
        assert runner._agent.wait_for_worker(1.0)
        assert len(executor.actions) <= 1 + MAXIMUM_PENDING_JOBS
    finally:
        executor.release.set()
        stop.set()
        assert runner.wait(2.0)


def test_shutdown_during_a_stalled_action_returns_and_leaves_no_late_answer() -> None:
    runner, backend, scene, executor, stop = start_live(
        [tool_call("act", {"lines": ["press #1"]}, "c1")])
    assert executor.entered.wait(1.0)
    backend.queue([RealtimeEvent(kind=EventKind.CLOSED)])
    assert wait_until(lambda: runner.reason is not None or backend.closed)
    assert runner.wait(2.0)
    answers_after_close = list(backend.answers)
    executor.release.set()
    assert runner._agent.wait_for_worker(1.0)

    assert backend.answers == answers_after_close == []
    assert not backend.pictures
    assert executor.cancelled and not stop.is_set()
