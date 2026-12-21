from __future__ import annotations

import queue
import threading
import time
from dataclasses import replace

import numpy as np

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.result import DONE, Result
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_runner_conversation import silence, tool_call


class QueueMicrophone:
    sample_rate = 16000

    def __init__(self) -> None:
        self.chunks: queue.Queue = queue.Queue()

    def __enter__(self) -> QueueMicrophone:
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        return None

    def read(self, timeout_in_seconds: float) -> np.ndarray | None:
        try:
            return self.chunks.get(timeout=min(timeout_in_seconds, 0.01))
        except queue.Empty:
            return None


class BlockingExecutor:
    def __init__(self) -> None:
        self.actions: list[str] = []
        self.entered = threading.Event()
        self.release = threading.Event()

    def run(self, action) -> Result:
        self.actions.append(action.line())
        self.entered.set()
        self.release.wait(2.0)
        return Result(DONE, action.line())


def wait_until(predicate, timeout_in_seconds: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.002)
    return bool(predicate())


class Live:
    def __init__(self, backend: FakeBackend, scene: Scene) -> None:
        self.backend = backend
        self.scene = scene
        self.microphone = QueueMicrophone()
        self.stop = StopFlag()
        self.emitted: list[tuple[str, dict]] = []
        tap = SessionTap(backend, lambda kind, data: self.emitted.append((kind, data)), "en")
        self.runner = ConversationRunner(tap, LiveAgent(tap, replace(scene.deps(), stop_flag=self.stop)),
                                         self.microphone, time.monotonic, self.stop, scene.task)

    def start(self) -> None:
        self.runner.start()

    def end(self, timeout: float = 2.0) -> bool:
        self.stop.set()
        return self.runner.wait(timeout)


def stalled_act() -> tuple[Live, BlockingExecutor]:
    scene = Scene()
    executor = BlockingExecutor()
    scene.executor = executor
    backend = FakeBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    live = Live(backend, scene)
    live.start()
    assert executor.entered.wait(1.0)

    return live, executor


def test_audio_keeps_flowing_while_a_slow_action_runs() -> None:
    live, executor = stalled_act()

    try:
        live.microphone.chunks.put(silence())
        live.backend.queue([RealtimeEvent(kind=EventKind.AUDIO, audio=b"reply!")])
        assert wait_until(lambda: len(live.backend.audio) >= 1)
        assert wait_until(lambda: live.scene.audio.played == [(b"reply!", 24000)])
    finally:
        executor.release.set()
        live.end()


def test_barge_in_during_a_slow_action_answers_once_and_discards_the_late_result() -> None:
    live, executor = stalled_act()

    try:
        live.backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        assert wait_until(lambda: live.backend.answers == [("c1", "interrupted")])
        executor.release.set()
        assert live.runner._agent.wait_for_worker(1.0)

        assert live.backend.answers == [("c1", "interrupted")]
        assert executor.actions == ["press #1"]
    finally:
        live.end()


def test_a_slow_capture_does_not_block_audio_or_send_a_cancelled_picture() -> None:
    scene = Scene()
    entered = threading.Event()
    release = threading.Event()

    def capture() -> bytes:
        entered.set()
        release.wait(2.0)
        return b"old-picture"

    scene.take_picture = capture
    backend = FakeBackend()
    live = Live(backend, scene)
    live.start()
    assert entered.wait(1.0)

    try:
        backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
        live.microphone.chunks.put(silence())
        assert wait_until(lambda: len(backend.audio) >= 1)
        assert wait_until(lambda: live.scene.audio.stopped == 1)
        release.set()
        assert live.runner._agent.wait_for_worker(1.0)

        assert backend.pictures == []
    finally:
        release.set()
        live.end()


def test_cancelling_a_slow_act_drops_queued_actions() -> None:
    scene = Scene()
    executor = BlockingExecutor()
    scene.executor = executor
    backend = FakeBackend([tool_call("act", {"lines": ["press #1"]}, "c1"),
                           tool_call("act", {"lines": ["press #2"]}, "c2")])
    live = Live(backend, scene)
    live.start()
    assert executor.entered.wait(1.0)
    backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])
    assert wait_until(lambda: ("c1", "interrupted") in backend.answers)
    executor.release.set()
    assert live.runner._agent.wait_for_worker(1.0)

    try:
        assert executor.actions == ["press #1"]
        assert ("c2", "interrupted") in backend.answers
        assert backend.answers.count(("c1", "interrupted")) == 1
        assert backend.answers.count(("c2", "interrupted")) == 1
    finally:
        live.end()
