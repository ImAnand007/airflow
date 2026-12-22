from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

from runtime.realtime.agent import LiveAgent
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState
from runtime.service import Service
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import tool_call
from tests.system.test_service_conversation_restart import Microphone

WAIT_IN_SECONDS = 2.0


class TalkingService(Service):
    """A service in a live conversation whose first turn delegates a task that ends when it is told to."""

    def __init__(self) -> None:
        super().__init__(overlay=False)
        self.stop_flag = StopFlag()
        self.conversations = threading.Semaphore(0)
        self.is_working, self.may_end = threading.Event(), threading.Event()
        self.backends: list[FakeBackend] = []

    def build(self) -> None:
        self._built = True

    def _conversation(self) -> ConversationRunner:
        scene = Scene()
        scene.stop = self.stop_flag
        task = DelegatedTask(self._work, self.stop_flag)
        backend = FakeBackend()
        self.backends.append(backend)
        tap = SessionTap(backend, self._emit, "en")
        agent = LiveAgent(tap, replace(scene.deps(), task=task))
        self.conversations.release()

        return ConversationRunner(tap, agent, Microphone(), time.monotonic, self.stop_flag, task)

    def _work(self, text: str) -> TaskOutcome:
        self.is_working.set()
        self.may_end.wait(5)
        return TaskOutcome(TaskState.DONE)


@pytest.fixture
def service() -> Iterator[TalkingService]:
    talking = TalkingService()
    talking.start()
    assert talking.conversations.acquire(timeout=WAIT_IN_SECONDS)
    talking.backends[0].queue([tool_call("task", {"operation": "delegate", "text": "book a table"}, "delegate")])
    assert talking.is_working.wait(WAIT_IN_SECONDS)

    yield talking

    talking.may_end.set()
    talking.stop()


def is_eventually(condition: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + WAIT_IN_SECONDS
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)

    return condition()


def test_a_setting_changed_while_a_delegated_task_runs_replaces_the_conversation(service: TalkingService) -> None:
    service.restart()
    assert is_eventually(service.stop_flag.is_set)
    service.may_end.set()

    assert service.conversations.acquire(timeout=WAIT_IN_SECONDS)
    assert service.running and not service.stop_flag.is_set()


def test_a_setting_changed_while_a_stopped_task_winds_down_replaces_the_conversation(service: TalkingService) -> None:
    service.backends[0].queue([tool_call("task", {"operation": "stop"}, "stop")])
    assert is_eventually(lambda: any(call == "stop" for call, _ in service.backends[0].answers))

    service.restart()
    service.may_end.set()

    assert service.conversations.acquire(timeout=WAIT_IN_SECONDS)
    assert service.running and not service.stop_flag.is_set()


def test_the_stop_key_pressed_while_the_task_of_a_replaced_conversation_ends_keeps_it_stopped(
        service: TalkingService) -> None:
    service.restart()
    assert is_eventually(service.stop_flag.is_set)
    service.stop_flag.set()
    service.may_end.set()

    service._thread.join(WAIT_IN_SECONDS)
    assert not service.running and service.stop_flag.is_set()
    assert not service.conversations.acquire(blocking=False)


def test_stopping_freefall_while_the_task_of_a_replaced_conversation_ends_keeps_it_stopped(
        service: TalkingService) -> None:
    service.restart()
    assert is_eventually(service.stop_flag.is_set)
    stopping = threading.Thread(target=service.stop)
    stopping.start()
    assert service._stopped.wait(WAIT_IN_SECONDS)
    service.may_end.set()

    stopping.join(WAIT_IN_SECONDS)
    assert not service.running
    assert not service.conversations.acquire(blocking=False)


def test_the_stop_key_pressed_after_the_stop_of_a_task_that_winds_down_wins_over_a_later_setting(
        service: TalkingService) -> None:
    service.backends[0].queue([tool_call("task", {"operation": "stop"}, "stop")])
    assert is_eventually(lambda: any(call == "stop" for call, _ in service.backends[0].answers))
    service.stop_flag.set()
    service.restart()
    service.may_end.set()

    service._thread.join(WAIT_IN_SECONDS)
    assert not service.running and service.stop_flag.is_set()


def test_the_stop_key_pressed_before_the_setting_changes_keeps_the_conversation_stopped(
        service: TalkingService) -> None:
    service.stop_flag.set()
    service.restart()
    service.may_end.set()

    service._thread.join(WAIT_IN_SECONDS)
    assert not service.running and service.stop_flag.is_set()
