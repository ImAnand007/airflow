from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from ..audio import MICROPHONE_ERROR_MESSAGE
from .bargein import is_stop_phrase
from .enums import EventKind
from .outbox import Kind, Outbox
from .resample import level, samples_of_pcm16
from .schema import RealtimeBackend, RealtimeEvent, SessionSetup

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


class SessionTap:
    def __init__(self, backend: RealtimeBackend, emit: Callable[[str, dict], None], language: str,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._backend = backend
        self._emit = emit
        self._language = language
        self._clock = clock
        self._outbox: Outbox | None = None
        self._turn_local = threading.local()
        self._ending: Reason | None = None
        self._barge_ins = 0
        self._played_level = 0.0
        self._played_until = 0.0
        self._playing_speech: set[int] = set()
        self.name = backend.name
        self.input_rate = backend.input_rate
        self.output_rate = backend.output_rate

    def enable_outbox(self) -> None:
        """Send provider traffic from one background consumer so blocking sends stay off the loop."""
        if self._outbox is None:
            self._outbox = Outbox()

    def open(self, setup: SessionSetup) -> None:
        """Connect and configure the session. Raises RealtimeError when it cannot."""
        self._backend.open(setup)
        self._emit("state", {"value": "listening"})

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio on to the session."""
        self._submit(Kind.AUDIO, lambda: self._backend.send_audio(pcm16))

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture on to the session."""
        self._submit(Kind.PICTURE, lambda: self._backend.send_picture(jpeg))

    def send_text(self, text: str) -> None:
        """Send typed text or a runtime note on to the session."""
        self._submit(Kind.CONTROL, lambda: self._backend.send_text(text))

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result to the session."""
        self._submit(Kind.CONTROL, lambda: self._backend.answer_tool(call_id, result))

    def begin_turn(self) -> None:
        """Start buffering one logical output turn, or forward its boundary directly."""
        method = getattr(self._backend, "begin_turn", None)
        outbox = self._outbox
        if outbox is None:
            if callable(method):
                method()
            return
        turn: list[Callable[[], None]] = []
        self._turn_local.turn = turn
        if callable(method):
            turn.append(method)

    def flush_turn(self) -> None:
        """Send the buffered output turn atomically, or forward its boundary directly."""
        method = getattr(self._backend, "flush_turn", None)
        outbox = self._outbox
        if outbox is None:
            if callable(method):
                method()
            return
        turn: list[Callable[[], None]] | None = getattr(self._turn_local, "turn", None)
        self._turn_local.turn = None
        if turn is None:
            if callable(method):
                outbox.submit(Kind.CONTROL, method)
            return
        if callable(method):
            turn.append(method)
        outbox.submit_many(Kind.CONTROL, turn)

    def cancel_response(self) -> None:
        """The reply in progress was cancelled: it is not playing any more."""
        self._played_level = 0.0
        self._played_until = 0.0
        outbox = self._outbox
        if outbox is None:
            self._backend.cancel_response()
            return
        outbox.cancel(self._backend.cancel_response)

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

    def close(self, *, drain: bool = False) -> None:
        """Close the session. Never raises."""
        outbox = self._outbox
        if outbox is not None:
            outbox.close(drain=drain)
        self._backend.close()

    def ended(self, reason: Reason | None) -> None:
        """The conversation is over: go idle, and tell the user what went wrong."""
        self.close(drain=reason in (None, Reason.MICROPHONE))
        message = ENDED_MESSAGES.get(reason)
        if message is not None:
            self._emit("error", {"message": message})

        self._emit("state", {"value": "idle"})

    def session_state(self) -> SessionState:
        """What the session is doing: why it ended, the barge-ins, how loud the reply is."""
        return SessionState(ending=self._ending, barge_ins=self._barge_ins,
                            played_level=self._played_level_now())

    def _submit(self, kind: Kind, operation: Callable[[], None]) -> None:
        outbox = self._outbox
        if outbox is None:
            operation()
            return
        turn: list[Callable[[], None]] | None = getattr(self._turn_local, "turn", None)
        if turn is not None:
            turn.append(operation)
            return
        outbox.submit(kind, operation)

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
