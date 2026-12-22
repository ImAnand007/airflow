from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import preferences
from runtime.conversationrun import run_conversation
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeBackend, RealtimeEvent
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import FakeMicrophone, reply_audio
from tests.realtime.test_runner_started import WrapperService


@pytest.fixture(autouse=True)
def openai_selected(tmp_path: Path) -> Iterator[None]:
    preferences.save(preferences.Preferences(conversation="openai"), str(tmp_path / "settings.json"))
    yield
    preferences.reset()


def service_over(backend: RealtimeBackend, scene: Scene) -> WrapperService:
    service = WrapperService()
    tap = SessionTap(backend, service._emit, "en")
    agent = LiveAgent(tap, replace(scene.deps(), stop_flag=service.stop_flag))
    service.runner = ConversationRunner(tap, agent, FakeMicrophone(), time.monotonic, service.stop_flag, scene.task)

    return service


def test_a_conversation_that_ends_silences_the_reply_still_queued() -> None:
    scene = Scene()
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio())])
    backend.queue([RealtimeEvent(kind=EventKind.FAILED)])

    service = service_over(backend, scene)
    service.audio_out = scene.audio

    run_conversation(service)

    assert len(scene.audio.played) == 1
    assert scene.audio.stopped == 1
    assert service.audio_out is None
