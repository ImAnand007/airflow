from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass, replace

import pytest

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, Reason, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.realtime.task import TASK_JOIN_TIMEOUT_IN_SECONDS, DelegatedTask
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import FakeMicrophone, reply_audio, tool_call
from tests.realtime.test_runner_worker import wait_until
from tests.realtime.test_task_safety import blocking_task


@dataclass
class SlowTask:
    """A conversation whose delegated task takes longer to stop than the stop waits."""

    scene: Scene
    backend: FakeBackend
    runner: ConversationRunner
    task: DelegatedTask
    release: threading.Event

    def finish(self) -> None:
        self.release.set()
        assert self.task.wait(1.0)


@pytest.fixture
def slow() -> Iterator[SlowTask]:
    scene = Scene()
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    backend = FakeBackend()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), task=task))
    runner = ConversationRunner(tap, agent, FakeMicrophone(), lambda: 10.0, scene.stop, task)

    yield SlowTask(scene, backend, runner, task, release)

    release.set()
    agent.close_worker(cancel=True, timeout_in_seconds=0.1)
    tap.close()


def barge_in() -> list[RealtimeEvent]:
    return [RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio()),
            RealtimeEvent(kind=EventKind.SPEECH_STARTED)]


def assert_next_action_runs(slow: SlowTask) -> None:
    slow.finish()
    slow.runner._turn()
    slow.backend.queue([tool_call("act", {"lines": ["press #1"]}, "act")])
    slow.runner._turn()

    assert wait_until(lambda: ("act", "done") in slow.backend.answers)


def test_stopping_a_slow_task_by_voice_keeps_the_conversation_open(slow: SlowTask) -> None:
    slow.backend.queue([tool_call("task", {"operation": "stop"}, "stop")])

    slow.runner._turn()

    assert slow.runner.reason is None
    assert slow.scene.stop.is_set()
    assert_next_action_runs(slow)


def test_talking_over_the_reply_while_a_slow_task_runs_keeps_the_conversation_open(slow: SlowTask) -> None:
    slow.backend.queue(barge_in())
    slow.backend.queue(barge_in())

    slow.runner._turn()
    slow.runner._turn()

    assert slow.runner.reason is None
    assert slow.scene.stop.is_set()
    assert_next_action_runs(slow)


def test_the_stop_key_ends_the_conversation_while_a_slow_task_winds_down(slow: SlowTask) -> None:
    slow.backend.queue([tool_call("task", {"operation": "stop"}, "stop")])
    slow.runner._turn()

    slow.scene.stop.set()
    slow.runner._turn()

    assert slow.runner.reason == Reason.STOPPED
    slow.finish()
    assert slow.scene.stop.is_set()


@pytest.mark.parametrize("before", [[], barge_in()])
def test_a_failed_conversation_releases_the_stop_of_its_slow_task(slow: SlowTask,
                                                                  before: list[RealtimeEvent]) -> None:
    slow.backend.queue(before)
    slow.backend.queue([RealtimeEvent(kind=EventKind.FAILED)])

    slow.runner.start()
    assert not slow.runner.wait(2 * TASK_JOIN_TIMEOUT_IN_SECONDS)
    assert slow.scene.stop.is_set()
    slow.release.set()

    assert slow.runner.wait(1.0)
    assert not slow.scene.stop.is_set()
