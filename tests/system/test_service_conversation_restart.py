from __future__ import annotations

import threading
import time

import numpy as np

from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.service import Service
from runtime.stopflag import StopFlag


class Microphone:
    sample_rate = 16000

    def __init__(self) -> None:
        self.opened = threading.Event()
        self.closed = threading.Event()

    def __enter__(self) -> Microphone:
        self.opened.set()
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        self.closed.set()

    def read(self, timeout_in_seconds: float) -> np.ndarray:
        self.closed.wait(timeout_in_seconds)
        return np.zeros(160, dtype=np.float32)


class Agent:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop
        self.entered = threading.Event()
        self.resume = threading.Event()
        self.is_closed = False
        self.first = True

    def step(self, timeout_in_seconds: float) -> None:
        if not self.first:
            return
        self.first = False
        self.entered.set()
        self.resume.wait(5)
        self.stop.clear()

    def forget_barge_in(self) -> None:
        pass


class ConversationService(Service):
    def __init__(self) -> None:
        self.events: list[str] = []
        super().__init__(overlay=False, on_event=self.record)
        self.stop_flag = StopFlag()
        self.microphones: list[Microphone] = []
        self.agents: list[Agent] = []
        self.created = threading.Event()
        self.replaced = threading.Event()

    def record(self, kind: str, data: dict) -> None:
        if kind == "state":
            self.events.append(data["value"])

    def _on_state(self, value: str) -> None:
        pass

    def build(self) -> None:
        self._built = True

    def _conversation(self) -> ConversationRunner:
        microphone = Microphone()
        agent = Agent(self.stop_flag)
        self.microphones.append(microphone)
        self.agents.append(agent)
        self.created.set()
        if len(self.agents) > 1:
            self.replaced.set()
        tap = SessionTap(FakeBackend(), self._emit, "en")
        return ConversationRunner(tap, agent, microphone, time.monotonic, self.stop_flag)


class DelayedMicrophone(Microphone):
    def __init__(self) -> None:
        super().__init__()
        self.reading = threading.Event()
        self.resume = threading.Event()

    def read(self, timeout_in_seconds: float) -> np.ndarray:
        self.reading.set()
        self.resume.wait(5)
        return np.ones(160, dtype=np.float32)


class DelayedConversationService(ConversationService):
    def __init__(self) -> None:
        super().__init__()
        self.microphone = DelayedMicrophone()
        self.backend = FakeBackend()
        self.allow_replacement = threading.Event()

    def _conversation(self) -> ConversationRunner:
        if self.agents:
            self.allow_replacement.wait(5)
        agent = Agent(self.stop_flag)
        agent.resume.set()
        self.agents.append(agent)
        self.created.set()
        tap = SessionTap(self.backend, self._emit, "en")
        return ConversationRunner(tap, agent, self.microphone, time.monotonic, self.stop_flag)


class BlockingConstruction(ConversationService):
    def __init__(self) -> None:
        super().__init__()
        self.constructing = threading.Event()
        self.resume = threading.Event()

    def _conversation(self) -> ConversationRunner:
        self.constructing.set()
        self.resume.wait(5)
        return super()._conversation()


def test_retirement_survives_a_barge_in_clearing_the_command_flag() -> None:
    service = ConversationService()
    service.start()
    assert service.created.wait(2)
    agent = service.agents[0]
    microphone = service.microphones[0]
    assert agent.entered.wait(2)
    restart = threading.Thread(target=service.restart)

    try:
        restart.start()
        assert service._halt.wait(2)
        agent.resume.set()
        assert microphone.closed.wait(1)
    finally:
        agent.resume.set()
        service.stop()
        restart.join(4)


def test_the_client_is_listening_while_the_conversation_microphone_is_open() -> None:
    service = ConversationService()
    service.start()
    assert service.created.wait(2)
    agent = service.agents[0]

    try:
        assert agent.entered.wait(2)
        assert service.microphones[0].opened.is_set()
        assert service.events[-1] == "listening"
    finally:
        agent.resume.set()
        service.stop()


def test_switch_does_not_publish_stopped_while_the_replacement_is_streaming() -> None:
    service = ConversationService()
    service.start()
    assert service.created.wait(2)
    first = service.agents[0]
    assert first.entered.wait(2)

    try:
        service.restart()
        first.resume.set()
        assert service.replaced.wait(2)
        second = service.agents[1]
        assert second.entered.wait(2)
        assert service.microphones[0].closed.is_set()
        assert service.events[-1] == "listening"
        assert "stopped" not in service.events
    finally:
        for agent in service.agents:
            agent.resume.set()
        service.stop()


def test_retirement_does_not_send_a_chunk_read_after_the_setting_changes() -> None:
    service = DelayedConversationService()
    service.start()
    assert service.microphone.reading.wait(2)

    try:
        service.restart()
        service.microphone.resume.set()
        assert service.microphone.closed.wait(2)
        assert service.backend.audio == []
    finally:
        service.microphone.resume.set()
        service.allow_replacement.set()
        service.stop()


def test_stop_during_conversation_construction_keeps_the_microphone_closed() -> None:
    service = BlockingConstruction()
    service.start()
    assert service.constructing.wait(2)

    try:
        service.stop_flag.set()
        service.resume.set()
        assert service.created.wait(2)
        service._thread.join(2)
        assert not service.microphones[0].opened.is_set()
    finally:
        service.resume.set()
        for agent in service.agents:
            agent.resume.set()
        service.stop()
