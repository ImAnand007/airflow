from __future__ import annotations

import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import preferences
from runtime.conversationrun import run_conversation
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import silence, tool_call
from tests.realtime.test_runner_worker import BlockingExecutor, Live, QueueMicrophone, wait_until


class BlockingSendBackend(FakeBackend):
    def __init__(self, events=()) -> None:
        super().__init__(events)
        self.send_entered = threading.Event()
        self.send_release = threading.Event()

    def answer_tool(self, call_id: str, result: str) -> None:
        self.send_entered.set()
        self.send_release.wait(3.0)
        super().answer_tool(call_id, result)


class WrapperService:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self._lock = threading.RLock()
        self._halt = threading.Event()
        self._stopped = threading.Event()
        self._restart_revision: int | None = None
        self.stop_flag = StopFlag()
        self.events: list[tuple[str, dict]] = []
        self.runner: ConversationRunner | None = None

    def is_set(self) -> bool:
        return self._halt.is_set() or self._stopped.is_set() or self.stop_flag.is_set()

    def _conversation(self) -> ConversationRunner | None:
        return self.runner

    def _emit(self, kind: str, data: dict) -> None:
        self.events.append((kind, data))


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_a_blocked_provider_send_does_not_delay_stop_or_shutdown() -> None:
    backend = BlockingSendBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    live = Live(backend, Scene())
    live.start()
    assert backend.send_entered.wait(1.0)

    try:
        backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        assert wait_until(lambda: live.scene.audio.stopped == 1)
        live.stop.set()
        assert live.runner.wait(1.0)
    finally:
        backend.send_release.set()
        live.runner.wait(2.0)


def test_the_production_gate_forwards_follow_up_speech_while_a_barge_in_is_held(
        tmp_path: Path) -> None:
    preferences.save(preferences.Preferences(conversation="gemini"),
                     str(tmp_path / "settings.json"))
    scene = Scene()
    executor = BlockingExecutor()
    scene.executor = executor
    backend = FakeBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    service = WrapperService()
    microphone = QueueMicrophone()
    tap = SessionTap(backend, service._emit, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=service.stop_flag))
    service.runner = ConversationRunner(tap, agent, microphone, time.monotonic,
                                        service.stop_flag, scene.task)
    conversation = threading.Thread(target=run_conversation, args=(service,), daemon=True)
    conversation.start()
    assert executor.entered.wait(1.0)

    try:
        backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        assert wait_until(lambda: agent.is_holding_barge_in_stop())
        microphone.chunks.put(silence())
        assert wait_until(lambda: len(backend.audio) >= 1)
        service._halt.set()
        assert service.runner.wait(0.8)
    finally:
        executor.release.set()
        service._halt.set()
        service.stop_flag.set()
        conversation.join(2.0)
        preferences.reset()

    assert not conversation.is_alive()
