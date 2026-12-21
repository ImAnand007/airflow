from __future__ import annotations

import threading
import time
from dataclasses import replace

from runtime.guide import gate
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _task_runner
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeCloud, FakeParts
from tests.realtime.test_runner_conversation import FakeMicrophone, MovingClock, reply_audio
from tests.realtime.test_runner_worker import wait_until
from tests.support.live_fakes import FakeExecutor


def call(tool: str, arguments: dict[str, object], call_id: str) -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, tool=tool, arguments=arguments, call_id=call_id)


def blocking_task(stop: StopFlag) -> tuple[DelegatedTask, threading.Event, threading.Event]:
    entered = threading.Event()
    release = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        release.wait(3.0)
        return TaskOutcome(TaskState.DONE)

    return DelegatedTask(run, stop), entered, release


def test_act_and_mark_are_refused_before_resolving_while_a_task_runs() -> None:
    scene = Scene([call("act", {"lines": ['press @"search field"']}, "act"),
                   call("mark", {"lines": ["press #1"]}, "mark"),
                   call("find", {"target": "search field"}, "find")])
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task))

    try:
        agent.step(0.0)
        assert scene.executor.actions == []
        assert scene.marked == []
        assert "task" in scene.backend.answers[0][1]
        assert "task" in scene.backend.answers[1][1]
        assert scene.backend.answers[2] == ("find", "t1")
        assert scene.reads == 1
    finally:
        release.set()
        assert task.wait(1.0)


def test_task_stop_joins_and_clears_its_own_shared_stop() -> None:
    stop = StopFlag()
    entered = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        while not stop.is_set():
            threading.Event().wait(0.001)
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, stop)
    task.start("work")
    assert entered.wait(1.0)

    assert task.stop() == "stopped"
    assert task.wait(1.0)
    assert not stop.is_set()


def test_a_new_stop_during_join_is_not_cleared() -> None:
    stop = StopFlag()
    entered = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        while not stop.is_set():
            threading.Event().wait(0.001)
        stop.set()
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, stop)
    task.start("work")
    assert entered.wait(1.0)

    task.stop()

    assert task.wait(0.0)
    assert stop.is_set()
    assert stop.revision() == 2


def test_a_worker_outliving_the_join_leaves_the_stop_set() -> None:
    stop = StopFlag()
    task, entered, release = blocking_task(stop)
    task.start("work")
    assert entered.wait(1.0)

    try:
        task.stop()
        assert stop.is_set()
        assert not task.wait(0.0)
    finally:
        release.set()
        assert task.wait(1.0)


def test_task_completion_invalidates_a_reference_obtained_during_work() -> None:
    scene = Scene([call("find", {"target": "search field"}, "find")])
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task))
    agent.step(0.0)
    assert scene.backend.answers == [("find", "t1")]

    release.set()
    assert task.wait(1.0)
    scene.backend.queue([call("act", {"lines": ["press @t1"]}, "act")])
    agent.step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers[-1] == ("act", "failed")


def test_switching_to_guide_mode_stops_a_running_task() -> None:
    scene = Scene()
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task))
    scene.guided = True

    try:
        agent.step(0.0)
        assert task.should_stop()
    finally:
        release.set()
        assert task.wait(1.0)


def test_barge_in_does_not_clear_the_stop_for_a_worker_that_is_still_running() -> None:
    scene = Scene()
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio()),
                           RealtimeEvent(kind=EventKind.SPEECH_STARTED)])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), task=task))
    runner = ConversationRunner(tap, agent, FakeMicrophone(), MovingClock(), scene.stop, task)

    try:
        runner._turn()
        assert scene.stop.is_set()
    finally:
        release.set()
        assert task.wait(1.0)


def test_stopping_during_planner_refresh_prevents_submission() -> None:
    entered = threading.Event()
    release = threading.Event()
    cloud = FakeCloud(Report(lang="en", transcript="work", finished=True))
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=cloud)

    def refresh() -> None:
        entered.set()
        release.wait(3.0)

    parts.live.refresh_planner = refresh
    task = _task_runner(parts)
    task.start("work")
    assert entered.wait(1.0)
    stopping = threading.Thread(target=task.stop)
    stopping.start()
    deadline = time.monotonic() + 1.0
    while not task.should_stop() and time.monotonic() < deadline:
        threading.Event().wait(0.001)
    assert task.should_stop()
    release.set()
    stopping.join(1.0)

    assert task.wait(1.0)
    assert cloud.calls == []
    assert task.status() == "stopped"


def test_task_stop_does_not_erase_an_existing_stop() -> None:
    stop = StopFlag()
    task, entered, release = blocking_task(stop)
    task.start("work")
    assert entered.wait(1.0)
    stop.set()
    release.set()

    task.stop()

    assert task.wait(1.0)
    assert stop.is_set()


def test_a_task_stop_keeps_the_conversation_open_for_the_next_action() -> None:
    scene = Scene()
    entered = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        while not scene.stop.is_set():
            threading.Event().wait(0.001)
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    backend = FakeBackend([call("task", {"operation": "stop"}, "stop")])
    backend.queue([call("act", {"lines": ["press #1"]}, "act")])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), task=task))
    runner = ConversationRunner(tap, agent, FakeMicrophone(), MovingClock(), scene.stop, task)

    runner._turn()
    assert runner.reason is None
    runner._turn()
    assert agent.wait_for_worker(1.0)
    assert wait_until(lambda: len(backend.answers) >= 2)

    assert backend.answers == [("stop", "stopped"), ("act", "done")]
    assert [action.line() for action in scene.executor.actions] == ["press #1"]


def test_reference_from_before_a_task_is_invalid_after_completion() -> None:
    scene = Scene([call("find", {"target": "search field"}, "find")])
    task, entered, release = blocking_task(scene.stop)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task))
    agent.step(0.0)
    task.start("work")
    assert entered.wait(1.0)
    release.set()
    assert task.wait(1.0)
    scene.backend.queue([call("act", {"lines": ["press @t1"]}, "act")])

    agent.step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers[-1] == ("act", "failed")


def test_task_finishing_during_action_dispatch_forces_a_fresh_screen() -> None:
    scene = Scene([call("find", {"target": "search field"}, "find")])
    entered = threading.Event()
    release = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        release.wait(2.0)
        return TaskOutcome(TaskState.DONE)

    class FinishesDuringDispatch(DelegatedTask):
        checks_until_finished = 0

        def is_running(self) -> bool:
            if self.checks_until_finished:
                self.checks_until_finished -= 1
                if not self.checks_until_finished:
                    release.set()
                    assert self.wait(1.0)
            return super().is_running()

    task = FinishesDuringDispatch(run, scene.stop)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task))
    agent.step(0.0)
    task.start("work")
    assert entered.wait(1.0)
    task.checks_until_finished = 2
    scene.backend.queue([call("act", {"lines": ['press @"search field"']}, "act")])

    agent.step(0.0)

    assert scene.reads == 2
    assert scene.backend.answers[-1] == ("act", "done")
