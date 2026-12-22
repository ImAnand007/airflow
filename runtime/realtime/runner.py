from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol, runtime_checkable

import numpy as np

from ..audio import MicrophoneUnavailable
from .agent import LiveAgent
from .resample import level, to_pcm16
from .tap import ENDED_MESSAGES as ENDED_MESSAGES
from .tap import SESSION_FAILED_MESSAGE as SESSION_FAILED_MESSAGE
from .tap import Reason, SessionState, SessionTap as SessionTap
from .task import DelegatedTask

MICROPHONE_READ_TIMEOUT_IN_SECONDS = 0.05
BACKEND_POLL_TIMEOUT_IN_SECONDS = 0.05
MICROPHONE_STALL_IN_SECONDS = 5.0
WORKER_DRAIN_TIMEOUT_IN_SECONDS = 0.25
ECHO_MARGIN_RATIO = 2.0
AUDIBLE_REPLY_LEVEL = 0.01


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
        self.retiring: Callable[[], bool] = lambda: False
        self.on_started: Callable[[], None] | None = None
        self._task = task
        self._thread: threading.Thread | None = None
        self._last_chunk_at = clock()
        self.reason: Reason | None = None
        enable_outbox = getattr(self._backend, "enable_outbox", None)
        if callable(enable_outbox):
            enable_outbox()

    def start(self) -> None:
        """Drive the conversation on a thread of its own, so a stop can be handled while it runs."""
        self._enable_worker()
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
        self._enable_worker()
        try:
            with self._microphone:
                if not self.retiring() and not self._stop.is_set():
                    self._notify_started()
                while self.reason is None:
                    self._turn()
        except MicrophoneUnavailable:
            self.reason = Reason.MICROPHONE
        finally:
            self._finish()

    def _notify_started(self) -> None:
        callback = self.on_started
        self.on_started = None
        if callback is not None:
            callback()

    def _enable_worker(self) -> None:
        enable = getattr(self._agent, "enable_worker", None)
        if callable(enable):
            enable()

    def _finish(self) -> None:
        try:
            close_worker = getattr(self._agent, "close_worker", None)
            if callable(close_worker):
                cancel = self.reason in (Reason.STOPPED, Reason.CLOSED, Reason.FAILED)
                close_worker(cancel=cancel, timeout_in_seconds=WORKER_DRAIN_TIMEOUT_IN_SECONDS)
        finally:
            try:
                close_observation = getattr(self._agent, "close_observation", None)
                if callable(close_observation):
                    close_observation()
            finally:
                self._end_session()

    def _end_session(self) -> None:
        try:
            if self._task is not None:
                self._task.cancel()
            self._agent.forget_barge_in()
        finally:
            self._backend.ended(self.reason)

    def _turn(self) -> None:
        """Forward what the microphone heard, let the agent work, and see whether to go on."""
        self._enable_worker()
        chunk = self._read_chunk()
        if self.retiring():
            self.reason = Reason.STOPPED
            return
        state = self._backend.session_state()
        if chunk is not None:
            self._forward(chunk, state.played_level)

        self._agent.step(0.0 if chunk is not None else BACKEND_POLL_TIMEOUT_IN_SECONDS)

        ending = self._backend.session_state()
        self._agent.forget_barge_in()
        self.reason = self._ending(ending)

    def _read_chunk(self) -> np.ndarray | None:
        chunk = self._microphone.read(MICROPHONE_READ_TIMEOUT_IN_SECONDS)
        if chunk is not None:
            self._last_chunk_at = self._clock()

        return chunk

    def _forward(self, chunk: np.ndarray, played_level: float) -> None:
        """Send microphone audio on, and take the user's own voice over the reply as a barge-in."""
        if is_talking_over(level(chunk), played_level):
            self._agent.interrupt()

        self._backend.send_audio(to_pcm16(chunk, self._microphone.sample_rate, self._backend.input_rate))

    def _ending(self, state: SessionState) -> Reason | None:
        if self.retiring():
            return Reason.STOPPED
        if state.ending is not None:
            return state.ending
        if self._agent.is_closed:
            return Reason.CLOSED
        if self._stop.is_set():
            holds = getattr(self._agent, "is_holding_barge_in_stop", None)
            if not (callable(holds) and holds()):
                return Reason.STOPPED
        if self._clock() - self._last_chunk_at > MICROPHONE_STALL_IN_SECONDS:
            return Reason.MICROPHONE

        return None
