from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from runtime.audio import MicrophoneUnavailable
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resample import pcm16, samples_of_pcm16
from runtime.realtime.runner import ConversationRunner, Reason, SessionTap, SESSION_FAILED_MESSAGE
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene

MICROPHONE_RATE = 16000
CHUNK_SAMPLES = 1600


class FakeMicrophone:
    """A microphone the runner opens, hands the chunks it was given, then hears nothing."""

    sample_rate = MICROPHONE_RATE

    def __init__(self, chunks=(), failure: Exception | None = None) -> None:
        self._chunks = list(chunks)
        self._failure = failure
        self.reads = 0
        self.opens = 0
        self.closes = 0

    def __enter__(self) -> FakeMicrophone:
        """Open the microphone, or fail as a device that will not open does."""
        self.opens += 1
        if self._failure is not None:
            raise self._failure

        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        """Close the microphone, whatever ended the loop."""
        self.closes += 1

    def read(self, timeout_in_seconds: float) -> np.ndarray | None:
        """The next chunk it was given, or None when it has none left."""
        self.reads += 1
        if self._failure is not None:
            raise self._failure

        return self._chunks.pop(0) if self._chunks else None


class MovingClock:
    """A clock that moves on with every look, so a silent microphone can be reached in a test."""

    def __init__(self, step_in_seconds: float = 0.5) -> None:
        self.now = 0.0
        self._step = step_in_seconds

    def __call__(self) -> float:
        self.now += self._step
        return self.now


@dataclass
class Live:
    """One conversation under test: the runner, the fake screen and what the runtime emitted."""

    runner: ConversationRunner
    scene: Scene
    backend: FakeBackend
    emitted: list[tuple[str, dict]] = field(default_factory=list)


def silence() -> np.ndarray:
    return np.zeros(CHUNK_SAMPLES, dtype=np.float32)


def reply_audio() -> bytes:
    """A quarter of a second of the reply being played, as the backend sends it."""
    return pcm16(np.full(int(24000 * 0.25), 0.2, dtype=np.float32))


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def conversation(backend: FakeBackend | None = None, microphone=None, chunks=(),
                 stop: StopFlag | None = None, clock=None) -> Live:
    scene = Scene()
    scripted = backend if backend is not None else FakeBackend()
    heard = microphone if microphone is not None else FakeMicrophone(chunks)
    emitted: list[tuple[str, dict]] = []
    tap = SessionTap(scripted, lambda kind, data: emitted.append((kind, data)), "en")
    runner = ConversationRunner(tap, LiveAgent(tap, scene.deps()), heard,
                                clock or MovingClock(), stop or scene.stop)

    return Live(runner=runner, scene=scene, backend=scripted, emitted=emitted)


def test_microphone_audio_reaches_the_backend_at_its_input_rate() -> None:
    live = conversation(chunks=[np.full(CHUNK_SAMPLES, 0.25, dtype=np.float32)])

    live.runner.start()
    assert live.runner.wait(1.0)

    assert len(live.backend.audio) == 1
    assert len(live.backend.audio[0]) == 2400 * 2
    assert np.allclose(samples_of_pcm16(live.backend.audio[0]), 0.25, atol=1e-3)


def test_a_tool_call_runs_through_the_executor() -> None:
    live = conversation(backend=FakeBackend([tool_call("act", {"lines": ["press #1"]})]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert [action.line() for action in live.scene.executor.actions] == ["press #1"]
    assert live.backend.answers == [("c1", "done")]


def test_a_scripted_speech_start_cancels_the_reply_and_stops_playback() -> None:
    live = conversation(backend=FakeBackend([RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio()),
                                             RealtimeEvent(kind=EventKind.SPEECH_STARTED)]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.backend.cancelled == 1
    assert live.scene.audio.stopped == 1


def test_a_barge_in_does_not_end_the_conversation() -> None:
    backend = FakeBackend([RealtimeEvent(kind=EventKind.SPEECH_STARTED)])
    backend.queue([tool_call("act", {"lines": ["press #1"]}, "c2")])

    live = conversation(backend=backend, chunks=[silence(), silence()])

    live.runner.start()
    assert live.runner.wait(1.0)

    assert [action.line() for action in live.scene.executor.actions] == ["press #1"]


def test_a_closed_session_ends_the_conversation() -> None:
    live = conversation(backend=FakeBackend([RealtimeEvent(kind=EventKind.CLOSED)]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.runner.reason == Reason.CLOSED
    assert live.backend.closed


def test_a_failed_session_ends_the_conversation() -> None:
    live = conversation(backend=FakeBackend([RealtimeEvent(kind=EventKind.FAILED)]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.runner.reason == Reason.FAILED


def test_the_stop_flag_ends_the_conversation() -> None:
    stop = StopFlag()

    live = conversation(chunks=[silence()] * 1000, stop=stop, clock=time.monotonic)

    live.runner.start()
    stop.set()

    assert live.runner.wait(1.0)
    assert live.runner.reason == Reason.STOPPED
    assert live.backend.closed


def test_the_loop_ends_within_a_bounded_time_after_the_stop_flag_is_set() -> None:
    stop = StopFlag()

    live = conversation(chunks=[silence()] * 1000, stop=stop, clock=time.monotonic)

    live.runner.start()
    time.sleep(0.05)
    started = time.monotonic()
    stop.set()

    assert live.runner.wait(1.0)
    assert time.monotonic() - started < 1.0


def test_a_microphone_that_fails_ends_the_conversation() -> None:
    failed = FakeMicrophone(failure=MicrophoneUnavailable("the microphone stopped"))

    live = conversation(microphone=failed)

    live.runner.start()

    assert live.runner.wait(1.0)
    assert live.runner.reason == Reason.MICROPHONE
    assert live.backend.closed


def test_a_silent_microphone_ends_the_conversation() -> None:
    live = conversation()

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.runner.reason == Reason.MICROPHONE


def test_a_conversation_that_failed_tells_the_user() -> None:
    live = conversation(backend=FakeBackend([RealtimeEvent(kind=EventKind.FAILED)]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert ("error", {"message": SESSION_FAILED_MESSAGE}) in live.emitted


def test_a_conversation_that_was_stopped_tells_nothing() -> None:
    stop = StopFlag()

    live = conversation(chunks=[silence()] * 1000, stop=stop, clock=time.monotonic)

    live.runner.start()
    stop.set()
    assert live.runner.wait(1.0)

    assert not [event for event in live.emitted if event[0] == "error"]


def test_the_conversation_ends_idle() -> None:
    live = conversation()

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.emitted[-1] == ("state", {"value": "idle"})


def test_heard_text_reaches_the_runtime_as_a_transcript() -> None:
    live = conversation(backend=FakeBackend([RealtimeEvent(kind=EventKind.HEARD, text="open the notes")]))

    live.runner.start()
    assert live.runner.wait(1.0)

    assert ("transcript", {"text": "open the notes", "lang": "en"}) in live.emitted


def test_the_users_voice_over_the_reply_interrupts_it() -> None:
    reply = RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio())
    loud = np.full(CHUNK_SAMPLES, 0.5, dtype=np.float32)

    live = conversation(backend=FakeBackend([reply]), chunks=[silence(), loud])

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.backend.cancelled == 1
    assert live.scene.audio.stopped == 1


def test_the_reply_coming_back_into_the_microphone_is_not_the_user() -> None:
    reply = RealtimeEvent(kind=EventKind.AUDIO, audio=reply_audio())
    echo = np.full(CHUNK_SAMPLES, 0.05, dtype=np.float32)

    live = conversation(backend=FakeBackend([reply]), chunks=[silence(), echo])

    live.runner.start()
    assert live.runner.wait(1.0)

    assert live.backend.cancelled == 0
    assert live.scene.audio.stopped == 0

