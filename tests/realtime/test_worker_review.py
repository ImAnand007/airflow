from __future__ import annotations

import logging
import threading
from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.guide import gate
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _run
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resolver import Resolver
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene, screen
from tests.realtime.test_agent_observation import ChangedTask
from tests.realtime.test_build_guide import FakeParts
from tests.realtime.test_runner_conversation import FakeMicrophone, MovingClock, tool_call
from tests.realtime.test_runner_worker import QueueMicrophone, wait_until
from tests.support.live_fakes import FakeExecutor


def test_production_dispatch_checks_cancellation_after_the_fresh_screen_read() -> None:
    parts = FakeParts(gate.wrap(FakeExecutor()))
    started = threading.Event()
    release = threading.Event()
    cancelled = [False]

    def read_screen():
        started.set()
        release.wait(2.0)
        return screen()

    run = _run(parts, read_screen, None, lambda: cancelled[0])
    result: list[object] = []
    worker = threading.Thread(target=lambda: result.append(run(parse_line("press #1"))))
    worker.start()
    assert started.wait(1.0)
    cancelled[0] = True
    release.set()
    worker.join(1.0)

    assert not worker.is_alive()
    assert parts.live.ex.ran == []


def test_a_worker_tool_that_raises_answers_failed_without_logging_its_error(
        caplog: pytest.LogCaptureFixture) -> None:
    secret = "private screen text"
    scene = Scene([tool_call("find", {"target": "search field"}, "find")])

    def fail() -> None:
        raise RuntimeError(secret)

    scene.read_screen = fail
    backend = FakeBackend()
    stop = StopFlag()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop))
    microphone = QueueMicrophone()
    runner = ConversationRunner(tap, agent, microphone, lambda: 10.0, stop, scene.task)
    backend.queue([tool_call("find", {"target": "search field"}, "find")])
    with caplog.at_level(logging.DEBUG):
        runner.start()
        try:
            assert wait_until(lambda: len(backend.answers) >= 1)
            backend.queue([tool_call("say", {"text": "still alive"}, "say")])
            assert wait_until(lambda: ("say", "done") in backend.answers)
        finally:
            stop.set()
            assert runner.wait(2.0)

    assert backend.answers[0] == ("find", "failed")
    assert secret not in str(backend.answers)
    assert secret not in caplog.text


def test_a_screen_change_consumed_by_the_loop_rejects_the_workers_stale_target() -> None:
    scene = Scene()
    task = ChangedTask()
    entered = threading.Event()
    release = threading.Event()

    class BlockingResolver:
        def find(self, description: str, snapshot):
            entered.set()
            release.wait(2.0)
            return Resolver().find(description, snapshot)

    backend = FakeBackend([tool_call("find", {"target": "search field"}, "find")])
    stop = StopFlag()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop, task=task),
                      resolver=BlockingResolver())
    runner = ConversationRunner(tap, agent, QueueMicrophone(), lambda: 10.0, stop, task)
    agent.enable_worker()
    agent.step(0.0)
    assert entered.wait(1.0)
    task.changed = True
    agent.step(0.0)

    release.set()
    assert agent.wait_for_worker(1.0)
    try:
        assert wait_until(lambda: len(backend.answers) >= 1)
    finally:
        agent.close_observation()
        tap.ended(None)

    assert backend.answers == [("find", "not found")]
    assert agent._references == {}


def test_an_interrupted_check_does_not_ask_the_judge_after_a_fresh_read() -> None:
    scene = Scene([tool_call("check", {"question": "ready?"}, "c1")])
    entered = threading.Event()
    release = threading.Event()

    def read_screen():
        entered.set()
        release.wait(2.0)
        return screen()

    scene.read_screen = read_screen
    backend = FakeBackend()
    stop = StopFlag()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop))
    microphone = QueueMicrophone()
    runner = ConversationRunner(tap, agent, microphone, lambda: 10.0, stop, scene.task)
    backend.queue([tool_call("check", {"question": "ready?"}, "c1")])
    runner.start()
    try:
        assert entered.wait(1.0)
        backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        assert wait_until(lambda: ("c1", "interrupted") in backend.answers)
        release.set()
        assert agent.wait_for_worker(1.0)
    finally:
        release.set()
        stop.set()
        assert runner.wait(2.0)

    assert scene.judge.asked == []
