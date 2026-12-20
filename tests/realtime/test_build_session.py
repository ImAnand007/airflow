from __future__ import annotations

import queue
import time

import numpy as np

from runtime.realtime import tools
from runtime.realtime.build import OpenMicrophone
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resample import pcm16
from runtime.realtime.runner import SESSION_FAILED_MESSAGE, Reason, SessionState, SessionTap
from runtime.realtime.schema import RealtimeEvent

REPLY_AUDIO = pcm16(np.full(2400, 0.2, dtype=np.float32))
CHUNK = np.zeros(1280, dtype=np.float32)


class FakeMicrophoneDevice:
    """The microphone runtime/audio.py opens: its chunks arrive in a queue."""

    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self.enters = 0
        self.exits = 0

    def __enter__(self) -> FakeMicrophoneDevice:
        self.enters += 1
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        self.exits += 1


class Emitted:
    """A listener that keeps what the runtime emitted, and nothing else."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def __call__(self, kind: str, data: dict) -> None:
        self.events.append((kind, data))


class MutableClock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def tapped(events=(), clock=None, opened: bool = False) -> tuple[SessionTap, FakeBackend, Emitted]:
    backend = FakeBackend(events)
    emitted = Emitted()
    tap = SessionTap(backend, emitted, "es", clock=clock if clock is not None else time.monotonic)
    if opened:
        tap.open(tools.setup("es"))
    tap.poll(0.0)

    return tap, backend, emitted


def test_a_running_session_reports_no_ending() -> None:
    tap, _, _ = tapped()

    assert tap.session_state() == SessionState()


def test_the_microphone_is_opened_for_the_conversation() -> None:
    source = FakeMicrophoneDevice()

    with OpenMicrophone(source) as microphone:
        assert microphone.sample_rate == 16000

    assert (source.enters, source.exits) == (1, 1)


def test_a_chunk_that_arrived_is_read_from_the_microphone() -> None:
    source = FakeMicrophoneDevice()
    source.q.put(CHUNK)

    chunk = OpenMicrophone(source).read(0.0)

    assert chunk is not None and np.array_equal(chunk, CHUNK)


def test_a_microphone_that_has_nothing_gives_no_chunk() -> None:
    assert OpenMicrophone(FakeMicrophoneDevice()).read(0.0) is None


def test_opening_the_session_is_the_runtime_listening() -> None:
    _, _, emitted = tapped(opened=True)

    assert emitted.events[0] == ("state", {"value": "listening"})


def test_closing_the_session_is_the_runtime_idle() -> None:
    tap, backend, emitted = tapped()

    tap.ended(None)

    assert backend.closed is True
    assert emitted.events == [("state", {"value": "idle"})]


def test_a_session_that_failed_tells_the_user_when_it_ends() -> None:
    tap, _, emitted = tapped()

    tap.ended(Reason.FAILED)

    assert ("error", {"message": SESSION_FAILED_MESSAGE}) in emitted.events


def test_the_session_keeps_the_name_and_the_rates_of_its_backend() -> None:
    tap, _, _ = tapped()

    assert (tap.name, tap.input_rate, tap.output_rate) == ("fake", 24000, 24000)


def test_heard_text_reaches_the_runtime_as_a_transcript() -> None:
    _, _, emitted = tapped([RealtimeEvent(kind=EventKind.HEARD, text="abrí el correo")])

    assert emitted.events == [("transcript", {"text": "abrí el correo", "lang": "es"})]


def test_a_stop_phrase_counts_as_a_barge_in_and_is_not_shown() -> None:
    tap, _, emitted = tapped([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])

    assert tap.session_state().barge_ins == 1
    assert emitted.events == []


def test_the_level_of_the_reply_being_played_is_published() -> None:
    tap, _, _ = tapped([RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO)])

    assert tap.session_state().played_level > 0.1


def test_a_reply_that_has_been_played_is_not_heard_any_more() -> None:
    clock = MutableClock()
    tap, _, _ = tapped([RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO)], clock=clock)

    clock.advance(1.0)

    assert tap.session_state().played_level == 0.0


def test_a_cancelled_reply_is_not_playing() -> None:
    tap, backend, _ = tapped([RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO)])

    tap.cancel_response()

    assert backend.cancelled == 1
    assert tap.session_state().played_level == 0.0


def test_a_speech_start_counts_as_a_barge_in_and_silences_the_reply() -> None:
    events = [RealtimeEvent(kind=EventKind.AUDIO, audio=REPLY_AUDIO),
              RealtimeEvent(kind=EventKind.SPEECH_STARTED)]

    tap, _, _ = tapped(events)
    state = tap.session_state()

    assert state.barge_ins == 1
    assert state.played_level == 0.0


def test_a_closed_session_is_reported() -> None:
    tap, _, _ = tapped([RealtimeEvent(kind=EventKind.CLOSED)])

    assert tap.session_state().ending == Reason.CLOSED


def test_a_failed_session_is_reported() -> None:
    tap, _, _ = tapped([RealtimeEvent(kind=EventKind.FAILED)])

    assert tap.session_state().ending == Reason.FAILED


def test_what_the_agent_sends_reaches_the_session_unchanged() -> None:
    tap, backend, _ = tapped()

    tap.send_audio(b"pcm")
    tap.send_picture(b"jpeg")
    tap.send_text("hello")
    tap.answer_tool("c1", "done")

    assert (backend.audio, backend.pictures, backend.texts, backend.answers) == (
        [b"pcm"], [b"jpeg"], ["hello"], [("c1", "done")])
