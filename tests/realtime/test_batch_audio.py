from __future__ import annotations

import pytest

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import SessionTap
from runtime.realtime.schema import RealtimeEvent
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import reply_audio


@pytest.mark.parametrize("interruption", [
    RealtimeEvent(kind=EventKind.SPEECH_STARTED),
    RealtimeEvent(kind=EventKind.HEARD, text="stop it"),
])
def test_interruption_drops_later_audio_in_the_same_batch(interruption: RealtimeEvent) -> None:
    scene = Scene()
    audio = reply_audio()
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=audio), interruption,
                           RealtimeEvent(kind=EventKind.AUDIO, audio=b"old reply!")])
    backend.queue([RealtimeEvent(kind=EventKind.AUDIO, audio=b"new reply!")])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, scene.deps())

    agent.step(0.0)
    agent.step(0.0)

    assert scene.audio.stopped == 1
    assert scene.audio.played == [(audio, 24000), (b"new reply!", 24000)]
