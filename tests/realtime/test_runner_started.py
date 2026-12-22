from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from runtime import preferences
from runtime.audio import MicrophoneUnavailable
from runtime.conversationrun import run_conversation
from runtime.realtime.agent import LiveAgent
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, ENDED_MESSAGES, Reason, SessionTap
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene


class BlockingMicrophone:
    sample_rate = 16000

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.closed = threading.Event()

    def __enter__(self) -> BlockingMicrophone:
        """Signal that opening began and wait until the test lets it finish."""
        self.entered.set()
        self.release.wait(2.0)
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        """Record that the microphone closed."""
        self.closed.set()

    def read(self, timeout_in_seconds: float) -> np.ndarray:
        """Wait out the read timeout and return silence."""
        self.closed.wait(timeout_in_seconds)
        return np.zeros(160, dtype=np.float32)


class FailingMicrophone:
    sample_rate = 16000

    def __enter__(self) -> FailingMicrophone:
        """Fail as a microphone that cannot open does."""
        raise MicrophoneUnavailable("the microphone could not be opened")

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        pass

    def read(self, timeout_in_seconds: float) -> np.ndarray | None:
        return None


class WrapperService:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self._lock = threading.RLock()
        self._halt = threading.Event()
        self._stopped = threading.Event()
        self._restart_revision: int | None = None
        self.stop_flag = StopFlag()
        self.events: list[tuple[str, dict]] = []
        self.started = threading.Event()
        self.runner: ConversationRunner | None = None

    def is_set(self) -> bool:
        """Whether the service or its stop flag is set."""
        return self._halt.is_set() or self._stopped.is_set() or self.stop_flag.is_set()

    def _conversation(self) -> ConversationRunner | None:
        return self.runner

    def _emit(self, kind: str, data: dict) -> None:
        self.events.append((kind, data))
        if kind == "conversation_started":
            self.started.set()


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def service_for(microphone: BlockingMicrophone | FailingMicrophone) -> WrapperService:
    """Build a real runner over a fake microphone behind a wrapping service."""
    service = WrapperService()
    scene = Scene()
    tap = SessionTap(FakeBackend(), service._emit, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=service.stop_flag))
    service.runner = ConversationRunner(tap, agent, microphone, time.monotonic, service.stop_flag, scene.task)
    return service


def test_conversation_started_waits_for_the_microphone_to_open(tmp_path: Path) -> None:
    """The started event waits until the microphone has entered successfully."""
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    microphone = BlockingMicrophone()
    service = service_for(microphone)
    thread = threading.Thread(target=run_conversation, args=(service,), daemon=True)
    thread.start()

    try:
        assert microphone.entered.wait(1.0)
        assert not service.started.is_set()
        microphone.release.set()
        assert service.started.wait(1.0)
        service._halt.set()
        thread.join(1.0)
    finally:
        microphone.release.set()
        service._halt.set()
        service.stop_flag.set()
        thread.join(1.0)

    assert not thread.is_alive()
    assert ("conversation_started", {"conversation": "gemini"}) in service.events


def test_a_microphone_that_cannot_open_does_not_report_started(tmp_path: Path) -> None:
    """A microphone that fails to open reports a failure and never a start."""
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    service = service_for(FailingMicrophone())

    assert run_conversation(service) is False
    assert not service.started.is_set()
    assert ("conversation_failed",
            {"conversation": "gemini", "message": ENDED_MESSAGES[Reason.MICROPHONE]}) in service.events


def test_stopping_while_the_microphone_opens_does_not_report_started(tmp_path: Path) -> None:
    """Stopping during microphone open finishes without reporting a start."""
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    microphone = BlockingMicrophone()
    service = service_for(microphone)
    thread = threading.Thread(target=run_conversation, args=(service,), daemon=True)
    thread.start()

    try:
        assert microphone.entered.wait(1.0)
        service._halt.set()
        microphone.release.set()
        thread.join(1.0)
    finally:
        microphone.release.set()
        service._halt.set()
        service.stop_flag.set()
        thread.join(1.0)

    assert not thread.is_alive()
    assert not service.started.is_set()
    assert not [event for event in service.events if event[0] == "conversation_started"]


def test_the_stop_key_while_the_microphone_opens_does_not_report_started(tmp_path: Path) -> None:
    """The stop key during microphone open finishes without reporting a start."""
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    microphone = BlockingMicrophone()
    service = service_for(microphone)
    thread = threading.Thread(target=run_conversation, args=(service,), daemon=True)
    thread.start()

    try:
        assert microphone.entered.wait(1.0)
        service.stop_flag.set()
        microphone.release.set()
        thread.join(1.0)
    finally:
        microphone.release.set()
        service.stop_flag.set()
        thread.join(1.0)

    assert not thread.is_alive()
    assert not service.started.is_set()
    assert not [event for event in service.events if event[0] == "conversation_started"]
