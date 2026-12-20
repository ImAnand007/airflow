from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from runtime import preferences
from runtime.guide import gate
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _adopt_saved_mode
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeAudioOut, FakeBackend
from runtime.realtime.runner import ConversationRunner, Reason, SessionTap
from runtime.realtime.schema import RealtimeEvent
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeParts, saved_mode
from tests.realtime.test_runner_conversation import FakeMicrophone, MovingClock, reply_audio
from tests.realtime.test_task_safety import blocking_task, call
from tests.support.live_fakes import FakeExecutor


def test_saved_guide_mode_stops_the_worker_on_the_next_step(tmp_path: Path) -> None:
    saved_mode(tmp_path, "act")
    parts = FakeParts(gate.wrap(FakeExecutor()))
    scene = Scene()
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    deps = replace(scene.deps(), task=task, is_guided=lambda: _adopt_saved_mode(parts))
    agent = LiveAgent(scene.backend, deps)
    saved_mode(tmp_path, "guide")

    try:
        agent.step(0.0)
        assert task.should_stop()
        assert parts.live.guide.is_active()
    finally:
        release.set()
        assert task.wait(1.0)
        preferences.reset()


def test_a_new_stop_during_barge_in_is_not_cleared() -> None:
    scene = Scene()

    class AudioWithStop(FakeAudioOut):
        def stop(self) -> None:
            super().stop()
            scene.stop.set()

    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio()),
                           RealtimeEvent(kind=EventKind.SPEECH_STARTED)])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, replace(scene.deps(), audio_out=AudioWithStop()))
    runner = ConversationRunner(tap, agent, FakeMicrophone(), MovingClock(), scene.stop)

    runner._turn()

    assert scene.stop.is_set()
    assert runner.reason == Reason.STOPPED


def test_repeated_barge_ins_do_not_end_the_conversation() -> None:
    scene = Scene()
    backend = FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio()),
                           RealtimeEvent(kind=EventKind.SPEECH_STARTED),
                           RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = LiveAgent(tap, scene.deps())
    runner = ConversationRunner(tap, agent, FakeMicrophone(), MovingClock(), scene.stop)

    runner._turn()

    assert runner.reason is None
    assert not scene.stop.is_set()


def test_mark_does_not_run_after_a_stop_is_set() -> None:
    scene = Scene([call("mark", {"lines": ["press #1"]}, "mark")])
    scene.stop.set()

    scene.agent().step(0.0)

    assert scene.marked == []
    assert scene.backend.answers == [("mark", "interrupted")]


def test_a_new_task_does_not_start_after_a_stop_is_set() -> None:
    scene = Scene([call("task", {"operation": "delegate", "text": "work"}, "task")])
    scene.stop.set()

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == [("task", "interrupted")]
