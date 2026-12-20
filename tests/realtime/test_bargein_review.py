from __future__ import annotations

import numpy as np

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resample import pcm16
from runtime.realtime.runner import SessionTap
from runtime.realtime.schema import RealtimeEvent
from tests.realtime.scene import Scene
from tests.realtime.test_build_session import MutableClock, REPLY_AUDIO


def test_ordinary_speech_does_not_cancel_a_delegated_task() -> None:
    events = [RealtimeEvent(kind=EventKind.SPEECH_STARTED),
              RealtimeEvent(kind=EventKind.TOOL_CALL, tool="task", call_id="1",
                            arguments={"operation": "status"})]
    scene = Scene()
    backend = FakeBackend(events)
    tap = SessionTap(backend, lambda kind, data: None, "en")

    LiveAgent(tap, scene.deps()).step(0.0)

    assert scene.task.stopped == 0
    assert backend.answers == [("1", "done: the table is booked")]
    assert not scene.stop.is_set()


def test_speech_over_queued_reply_cancels_a_delegated_task() -> None:
    audio = pcm16(np.full(24000, 0.2, dtype=np.float32))
    events = [RealtimeEvent(kind=EventKind.AUDIO, audio=audio),
              RealtimeEvent(kind=EventKind.SPEECH_STARTED)]
    scene = Scene()
    backend = FakeBackend(events)
    tap = SessionTap(backend, lambda kind, data: None, "en")

    LiveAgent(tap, scene.deps()).step(0.0)

    assert scene.task.stopped == 1
    assert backend.cancelled == 1


def test_a_closed_agent_does_not_process_later_batches() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.FAILED, text="failure")])
    agent = scene.agent()
    agent.step(0.0)
    scene.backend.queue([RealtimeEvent(kind=EventKind.TOOL_CALL, tool="task", call_id="1",
                                       arguments={"operation": "delegate", "text": "work"})])

    agent.step(0.0)

    assert scene.task.started == []


def test_queued_reply_chunks_remain_playing_until_all_audio_is_played() -> None:
    clock = MutableClock()
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO),
                           RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO)])
    tap = SessionTap(backend, lambda kind, data: None, "en", clock=clock)
    tap.poll(0.0)
    clock.advance(0.15)
    speech = RealtimeEvent(kind=EventKind.SPEECH_STARTED)
    backend.queue([speech])

    tap.poll(0.0)

    assert tap.speech_was_playing(speech)


def test_cancelled_reply_is_no_longer_playing_for_the_next_speech_start() -> None:
    clock = MutableClock()
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO)])
    tap = SessionTap(backend, lambda kind, data: None, "en", clock=clock)
    tap.poll(0.0)
    tap.cancel_response()
    speech = RealtimeEvent(kind=EventKind.SPEECH_STARTED)
    backend.queue([speech])

    tap.poll(0.0)

    assert not tap.speech_was_playing(speech)
