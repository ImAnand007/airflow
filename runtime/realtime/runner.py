from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

import numpy as np

from ..audio import MICROPHONE_ERROR_MESSAGE, MicrophoneUnavailable
from .agent import LiveAgent
from .bargein import is_stop_phrase
from .enums import EventKind
from .resample import level, samples_of_pcm16, to_pcm16
from .schema import RealtimeBackend, RealtimeEvent, SessionSetup
from .task import DelegatedTask

MICROPHONE_READ_TIMEOUT_IN_SECONDS = 0.05
BACKEND_POLL_TIMEOUT_IN_SECONDS = 0.05
MICROPHONE_STALL_IN_SECONDS = 5.0
ECHO_MARGIN_RATIO = 2.0
AUDIBLE_REPLY_LEVEL = 0.01
SESSION_FAILED_MESSAGE = "the live conversation failed and was stopped"


class Reason(StrEnum):
    STOPPED = "stopped"
    CLOSED = "closed"
    FAILED = "failed"
    MICROPHONE = "microphone"


ENDED_MESSAGES = {Reason.MICROPHONE: MICROPHONE_ERROR_MESSAGE, Reason.FAILED: SESSION_FAILED_MESSAGE}


@dataclass(frozen=True)
class SessionState:
    ending: Reason | None = None
    barge_ins: int = 0
    played_level: float = 0.0


@runtime_checkable
class SessionBackend(Protocol):
    """The live session as the runner drives it."""

    input_rate: int

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio: 16-bit mono PCM at `input_rate`."""

    def session_state(self) -> SessionState:
        """What the session is doing: why it ended, the barge-ins, how loud the reply is."""

    def ended(self, reason: Reason | None) -> None:
        """The conversation is over for `reason`: close the session and tell the user."""


@runtime_checkable
class MicrophoneSource(Protocol):
    """A microphone the runner opens for as long as it listens, read without waiting."""

    sample_rate: int

    def __enter__(self) -> MicrophoneSource:
        """Open the microphone."""

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        """Close the microphone."""

    def read(self, timeout_in_seconds: float) -> np.ndarray | None:
        """The next chunk of mono audio, or None when none arrived in time."""


@runtime_checkable
class StopSignal(Protocol):
    """What ends the conversation, and what a barge-in is allowed to forget."""

    def is_set(self) -> bool:
        """Whether the conversation must stop."""

    def clear(self) -> None:
        """Forget a stop that only the reply in progress asked for."""


def is_talking_over(heard_level: float, played_level: float) -> bool:
    """Whether the microphone is hearing the user over the reply rather than the reply itself.

    The microphone keeps streaming while the reply plays, so the reply comes back in. Only energy
    this much louder than the reply's own level counts as the user talking over it
    (`ECHO_MARGIN_RATIO`); below the reply being audible at all (`AUDIBLE_REPLY_LEVEL`) the room is
    free and only the backend's own voice activity detection decides.
    """
    if played_level < AUDIBLE_REPLY_LEVEL:
        return False

    return heard_level > played_level * ECHO_MARGIN_RATIO


class ConversationRunner:
    def __init__(self, backend: SessionBackend, agent: LiveAgent, microphone: MicrophoneSource,
                 clock: Callable[[], float], stop: StopSignal,
                 task: DelegatedTask | None = None) -> None:
        """Store the collaborators; `clock` measures how long the microphone has been silent."""
        self._backend = backend
        self._agent = agent
        self._microphone = microphone
        self._clock = clock
        self._stop = stop
        self._task = task
        self._thread: threading.Thread | None = None
        self._last_chunk_at = clock()
        self._interrupts = 0
        self.reason: Reason | None = None

    def start(self) -> None:
        """Drive the conversation on a thread of its own, so a stop can be handled while it runs."""
        self._thread = threading.Thread(target=self._drive, name="freefall-conversation", daemon=True)
        self._thread.start()

    def wait(self, timeout_in_seconds: float | None = None) -> bool:
        """Block until the loop has ended, at most the timeout; True when it has ended."""
        thread = self._thread
        if thread is None:
            return True

        thread.join(timeout_in_seconds)

        return not thread.is_alive()

    def _drive(self) -> None:
        """Listen through the microphone and give the session back whatever happens."""
        try:
            with self._microphone:
                while self.reason is None:
                    self._turn()
        except MicrophoneUnavailable:
            self.reason = Reason.MICROPHONE
        finally:
            if self._task is not None:
                self._task.cancel()
            self._backend.ended(self.reason)

    def _turn(self) -> None:
        """Forward what the microphone heard, let the agent work, and see whether to go on."""
        chunk = self._read_chunk()
        state = self._backend.session_state()
        barge_ins = state.barge_ins + self._interrupts
        if chunk is not None:
            self._forward(chunk, state.played_level)

        self._agent.step(0.0 if chunk is not None else BACKEND_POLL_TIMEOUT_IN_SECONDS)

        ending = self._backend.session_state()
        self._forget_a_barge_in(barge_ins, ending.barge_ins + self._interrupts)
        self.reason = self._ending(ending)

    def _read_chunk(self) -> np.ndarray | None:
        chunk = self._microphone.read(MICROPHONE_READ_TIMEOUT_IN_SECONDS)
        if chunk is not None:
            self._last_chunk_at = self._clock()

        return chunk

    def _forward(self, chunk: np.ndarray, played_level: float) -> None:
        """Send microphone audio on, and take the user's own voice over the reply as a barge-in."""
        if is_talking_over(level(chunk), played_level):
            self._interrupts += 1
            self._agent.interrupt()

        self._backend.send_audio(to_pcm16(chunk, self._microphone.sample_rate, self._backend.input_rate))

    def _forget_a_barge_in(self, barge_ins: int, barge_ins_after: int) -> None:
        """A barge-in stops the reply, not the conversation: forget the stop it left behind."""
        if not self._stop.is_set() or barge_ins_after <= barge_ins:
            return

        self._stop.clear()

    def _ending(self, state: SessionState) -> Reason | None:
        if state.ending is not None:
            return state.ending
        if self._agent.is_closed:
            return Reason.CLOSED
        if self._stop.is_set():
            return Reason.STOPPED
        if self._clock() - self._last_chunk_at > MICROPHONE_STALL_IN_SECONDS:
            return Reason.MICROPHONE

        return None


class SessionTap:
    def __init__(self, backend: RealtimeBackend, emit: Callable[[str, dict], None], language: str,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._backend = backend
        self._emit = emit
        self._language = language
        self._clock = clock
        self._ending: Reason | None = None
        self._barge_ins = 0
        self._played_level = 0.0
        self._played_until = 0.0
        self._playing_speech: set[int] = set()
        self.name = backend.name
        self.input_rate = backend.input_rate
        self.output_rate = backend.output_rate

    def open(self, setup: SessionSetup) -> None:
        """Connect and configure the session. Raises RealtimeError when it cannot."""
        self._backend.open(setup)
        self._emit("state", {"value": "listening"})

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio on to the session."""
        self._backend.send_audio(pcm16)

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture on to the session."""
        self._backend.send_picture(jpeg)

    def send_text(self, text: str) -> None:
        """Send typed text or a runtime note on to the session."""
        self._backend.send_text(text)

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result to the session."""
        self._backend.answer_tool(call_id, result)

    def cancel_response(self) -> None:
        """The reply in progress was cancelled: it is not playing any more."""
        self._played_level = 0.0
        self._played_until = 0.0
        self._backend.cancel_response()

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """The events received so far, reported on as they arrive."""
        events = self._backend.poll(timeout_in_seconds)
        self._playing_speech.clear()
        for event in events:
            if event.kind == EventKind.SPEECH_STARTED and self._clock() < self._played_until:
                self._playing_speech.add(id(event))
            self._observe(event)

        return events

    def speech_was_playing(self, event: RealtimeEvent) -> bool:
        """Report whether the reply was playing when speech started."""
        return id(event) in self._playing_speech

    def close(self) -> None:
        """Close the session. Never raises."""
        self._backend.close()

    def ended(self, reason: Reason | None) -> None:
        """The conversation is over: go idle, and tell the user what went wrong."""
        self.close()
        message = ENDED_MESSAGES.get(reason)
        if message is not None:
            self._emit("error", {"message": message})

        self._emit("state", {"value": "idle"})

    def session_state(self) -> SessionState:
        """What the session is doing: why it ended, the barge-ins, how loud the reply is."""
        return SessionState(ending=self._ending, barge_ins=self._barge_ins,
                            played_level=self._played_level_now())

    def _observe(self, event: RealtimeEvent) -> None:
        if event.kind == EventKind.AUDIO:
            self._note_reply_audio(event.audio)
        elif event.kind == EventKind.HEARD and is_stop_phrase(event.text):
            self._note_barge_in()
        elif event.kind == EventKind.HEARD and event.text:
            self._emit("transcript", {"text": event.text, "lang": self._language})
        elif event.kind == EventKind.SPEECH_STARTED and self.speech_was_playing(event):
            self._note_barge_in()
        elif event.kind == EventKind.CLOSED:
            self._ending = Reason.CLOSED
        elif event.kind == EventKind.FAILED:
            self._ending = Reason.FAILED

    def _note_barge_in(self) -> None:
        self._barge_ins += 1
        self._played_level = 0.0
        self._played_until = 0.0

    def _note_reply_audio(self, pcm16_audio: bytes) -> None:
        if not pcm16_audio:
            return

        self._played_level = level(samples_of_pcm16(pcm16_audio))
        self._played_until = max(self._clock(), self._played_until) + len(pcm16_audio) / 2 / self.output_rate

    def _played_level_now(self) -> float:
        return self._played_level if self._clock() < self._played_until else 0.0
