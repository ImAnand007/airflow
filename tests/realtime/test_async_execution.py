from __future__ import annotations

import threading
import time
from dataclasses import replace

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.recall import access
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import FakeMicrophone, tool_call
from tests.realtime.test_runner_worker import QueueMicrophone, silence, wait_until


class OrderedBackend(FakeBackend):
    def __init__(self, events=()) -> None:
        super().__init__(events)
        self.events: list[str] = []

    def begin_turn(self) -> None:
        self.events.append("begin")

    def flush_turn(self) -> None:
        self.events.append("flush")

    def answer_tool(self, call_id: str, result: str) -> None:
        self.events.append("answer")
        super().answer_tool(call_id, result)

    def send_picture(self, jpeg: bytes) -> None:
        self.events.append("picture")
        super().send_picture(jpeg)


def runner_for(backend: FakeBackend, scene: Scene) -> tuple[ConversationRunner, LiveAgent]:
    stop = StopFlag()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop))
    runner = ConversationRunner(tap, agent, FakeMicrophone(), lambda: 10.0, stop, scene.task)

    return runner, agent


def test_an_async_completion_opens_and_flushes_its_own_turn_after_answer_and_picture() -> None:
    backend = OrderedBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    scene = Scene()
    entered = threading.Event()
    release = threading.Event()

    def run() -> None:
        entered.set()
        release.wait(2.0)

    scene.executor.on_run = run
    runner, agent = runner_for(backend, scene)
    runner._turn()
    assert entered.wait(1.0)
    assert wait_until(lambda: backend.events == ["begin", "flush"])
    release.set()
    assert agent.wait_for_worker(1.0)
    assert wait_until(lambda: backend.events == ["begin", "flush", "begin", "answer", "picture", "flush"])

    assert backend.answers == [("c1", "done")]


def test_an_async_tool_runs_untrusted_on_the_worker_thread() -> None:
    backend = FakeBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    scene = Scene()
    flags: list[bool] = []
    scene.executor.on_run = lambda: flags.append(access.trusted())
    runner, agent = runner_for(backend, scene)

    runner._turn()
    assert agent.wait_for_worker(1.0)
    runner._finish()

    assert flags == [False]
    assert access.trusted() is True
    assert backend.answers == [("c1", "done")]


def test_an_async_find_reference_expires_after_the_action_it_targets() -> None:
    backend = FakeBackend([tool_call("find", {"target": "search field"}, "find")])
    backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
    backend.queue([tool_call("act", {"lines": ["press @t1"]}, "again")])
    scene = Scene()
    runner, agent = runner_for(backend, scene)

    runner._turn()
    assert agent.wait_for_worker(1.0)
    runner._turn()
    assert agent.wait_for_worker(1.0)
    runner._turn()
    assert agent.wait_for_worker(1.0)
    runner._finish()

    assert backend.answers == [("find", "t1"), ("act", "done"), ("again", "failed")]
    assert [action.line() for action in scene.executor.actions] == ["press #1"]


def test_a_slow_check_does_not_block_audio_and_is_dropped_after_a_stop_phrase() -> None:
    backend = FakeBackend([tool_call("check", {"question": "ready?"}, "c1")])
    scene = Scene()
    entered = threading.Event()
    release = threading.Event()

    original = scene.judge.decide

    def decide(questions, evidence, timeout_in_seconds):
        entered.set()
        release.wait(2.0)
        return original(questions, evidence, timeout_in_seconds)

    scene.judge.decide = decide
    stop = StopFlag()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=stop))
    microphone = QueueMicrophone()
    runner = ConversationRunner(tap, agent, microphone, time.monotonic, stop, scene.task)
    runner.start()
    assert entered.wait(1.0)

    try:
        microphone.chunks.put(silence())
        assert wait_until(lambda: len(backend.audio) >= 1)
        backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        assert wait_until(lambda: backend.answers == [("c1", "interrupted")])
        release.set()
        assert agent.wait_for_worker(1.0)
        assert backend.answers == [("c1", "interrupted")]
    finally:
        release.set()
        stop.set()
        assert runner.wait(2.0)
