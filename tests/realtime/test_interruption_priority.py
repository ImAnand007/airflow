from __future__ import annotations

import numpy as np

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resample import pcm16
from runtime.realtime.runner import SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_agent import tool_call


def test_act_then_heard_stop_in_one_poll_runs_no_action_and_answers_interrupted_once() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1"]}, "c1"),
                   RealtimeEvent(kind=EventKind.HEARD, text="stop it")])

    scene.agent().step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers == [("c1", "interrupted")]


def test_speech_over_playback_preempts_an_earlier_tool_call_and_audio_in_the_same_poll() -> None:
    scene = Scene()
    audio = pcm16(np.full(2400, 0.2, dtype=np.float32))
    backend = FakeBackend([
        tool_call("act", {"lines": ["press #1"]}, "c1"),
        RealtimeEvent(kind=EventKind.AUDIO, audio=audio),
        RealtimeEvent(kind=EventKind.SPEECH_STARTED),
        RealtimeEvent(kind=EventKind.AUDIO, audio=b"old!"),
    ])
    tap = SessionTap(backend, lambda kind, data: None, "en")

    LiveAgent(tap, scene.deps()).step(0.0)

    assert scene.executor.actions == []
    assert backend.answers == [("c1", "interrupted")]
    assert scene.audio.stopped == 1
    assert backend.cancelled == 1
    assert scene.audio.played == []


def test_a_newer_stop_revision_is_not_cleared_by_forgetting_a_barge_in() -> None:
    scene = Scene()
    stop = StopFlag()
    scene.stop = stop
    audio = pcm16(np.full(2400, 0.2, dtype=np.float32))
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=audio),
                           RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, scene.deps())
    agent.step(0.0)
    assert agent.is_holding_barge_in_stop()
    stop.set()

    agent.forget_barge_in()

    assert stop.is_set()
    assert not agent.is_holding_barge_in_stop()


def test_retiring_listener_does_not_advance_the_restart_revision() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
    agent = scene.agent()
    agent.retiring = lambda: True
    revision = scene.stop.revision()
    agent.step(0.0)
    assert agent.is_closed and scene.stop.revision() == revision
