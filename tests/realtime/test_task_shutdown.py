from __future__ import annotations

import threading
from dataclasses import replace

from runtime.actions import parse_line
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import FakeMicrophone, MovingClock


def test_conversation_waits_for_blocked_worker_before_returning() -> None:
    scene = Scene()
    entered = threading.Event()
    release = threading.Event()
    def run(text: str) -> TaskOutcome:
        entered.set()
        release.wait(3.0)
        if not scene.stop.is_set():
            scene.executor.run(parse_line("press #1"))
        return TaskOutcome(TaskState.DONE)

    task = DelegatedTask(run, scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    backend = FakeBackend([RealtimeEvent(kind=EventKind.CLOSED)])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    runner = ConversationRunner(tap, LiveAgent(tap, replace(scene.deps(), task=task)),
                                FakeMicrophone(), MovingClock(), scene.stop, task)

    try:
        runner.start()
        assert not runner.wait(0.5)
        assert scene.stop.is_set()
    finally:
        release.set()
        assert runner.wait(2.0)

    assert not task.is_running()
    assert scene.executor.actions == []


def test_cleanup_preserves_an_existing_stop_revision() -> None:
    stop = StopFlag()
    entered = threading.Event()
    release = threading.Event()

    def run(text: str) -> TaskOutcome:
        entered.set()
        release.wait(2.0)
        return TaskOutcome(TaskState.DONE)

    task = DelegatedTask(run, stop)
    task.start("work")
    assert entered.wait(1.0)
    stop.set()
    cleanup = threading.Thread(target=task.cancel)
    cleanup.start()

    try:
        cleanup.join(0.5)
        assert cleanup.is_alive()
        assert stop.is_set()
        assert stop.revision() == 1
    finally:
        release.set()
        cleanup.join(1.0)

    assert not cleanup.is_alive()
    assert stop.revision() == 1
