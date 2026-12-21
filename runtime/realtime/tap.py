from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from ..audio import MICROPHONE_ERROR_MESSAGE
from . import settings
from .bargein import is_stop_phrase
from .enums import EventKind
from .outbox import MAXIMUM_PENDING_MESSAGES, Kind, Outbox
from .pictures import PicturePending, PictureSends
from .resample import level, samples_of_pcm16
from .schema import RealtimeBackend, RealtimeEvent, SessionSetup

if TYPE_CHECKING:
    from ..picturebudget import PictureContext

SESSION_FAILED_MESSAGE = "the live conversation failed and was stopped"
MAXIMUM_TERMINAL_ANSWERS = 256
Sender = Callable[[Callable[[], None]], None]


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
                 clock: Callable[[], float] = time.monotonic,
                 picture_permission: Callable[[PictureContext, int, Sequence[float]], bool] | None = None,
                 ) -> None:
        self._backend = backend
        self._emit = emit
        self._language = language
        self._clock = clock
        self._state_lock = threading.Lock()
        self._outbox: Outbox | None = None
        self._turn_local = threading.local()
        self._ending: Reason | None = None
        self._closed = False
        self._cancel_epoch = 0
        self._pictures = PictureSends(picture_permission, settings.picture_minimum_gap_seconds(), clock)
        self._terminal_answers: deque[str] = deque()
        self._barge_ins = 0
        self._played_level = 0.0
        self._played_until = 0.0
        self._playing_speech: set[int] = set()
        self.name = backend.name
        self.input_rate = backend.input_rate
        self.output_rate = backend.output_rate

    def enable_outbox(self, capacity: int = MAXIMUM_PENDING_MESSAGES) -> None:
        """Send provider traffic from one background consumer so blocking sends stay off the loop."""
        if self._outbox is None:
            self._outbox = Outbox(capacity=capacity, on_failure=self._outbound_failed)

    def authorize_picture(self, context: PictureContext, number: int, frame: Sequence[float]) -> None:
        """Remember the narrow identity and geometry of the newest frame that may be sent."""
        self._pictures.authorize(context, number, frame)

    def open(self, setup: SessionSetup) -> None:
        """Connect and configure the session. Raises RealtimeError when it cannot."""
        self._backend.open(setup)
        self._emit("state", {"value": "listening"})

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio on to the session."""
        self._submit(Kind.AUDIO, lambda ensure: self._backend.send_audio(pcm16))

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture on to the session."""
        pending = self._pictures.pending(jpeg)
        epoch = self._epoch()
        self._submit(Kind.PICTURE, lambda ensure: self._send_picture(pending, epoch, ensure))

    def send_text(self, text: str) -> None:
        """Send typed text or a runtime note on to the session."""
        sender = self._control_sender(self._epoch(), lambda: self._backend.send_text(text))
        self._submit(Kind.CONTROL, sender)

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result to the session, keeping one terminal interruption answer."""
        if result == settings.result("interrupted"):
            if not self._record_terminal(call_id):
                return
            sender = self._control_sender(None, lambda: self._backend.answer_tool(call_id, result))
            self._submit(Kind.TERMINAL, sender)
            return
        sender = self._control_sender(self._epoch(), lambda: self._backend.answer_tool(call_id, result))
        self._submit(Kind.CONTROL, sender)

    def begin_turn(self) -> None:
        """Start buffering one logical output turn, or forward its boundary directly."""
        method = getattr(self._backend, "begin_turn", None)
        if self._outbox is not None:
            self._turn_local.turn = []
            return
        if callable(method):
            self._attempt(method)

    def flush_turn(self) -> None:
        """Send the buffered output turn atomically, or forward its boundary directly."""
        method = getattr(self._backend, "flush_turn", None)
        outbox = self._outbox
        if outbox is None:
            if callable(method):
                self._attempt(method)
            return
        entries: list[tuple[Kind, Sender]] | None = getattr(self._turn_local, "turn", None)
        self._turn_local.turn = None
        if entries is None:
            if callable(method):
                self._submit(Kind.CONTROL, lambda ensure: self._attempt(method))
            return
        if not entries:
            return
        begin = getattr(self._backend, "begin_turn", None)
        kind = Kind.TERMINAL if any(entry_kind == Kind.TERMINAL for entry_kind, _ in entries) else Kind.TURN
        self._submit(kind, self._turn_sender(
            begin if callable(begin) else None, method if callable(method) else None, entries))

    def cancel_response(self) -> None:
        """The reply in progress was cancelled: it is not playing any more."""
        self._played_level = 0.0
        self._played_until = 0.0
        with self._state_lock:
            self._cancel_epoch += 1
        self._pictures.clear()
        outbox = self._outbox
        if outbox is None:
            self._attempt(self._backend.cancel_response)
            return
        if not outbox.cancel(self._backend.cancel_response) and not outbox.is_closed:
            self._outbound_failed()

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
        with self._state_lock:
            self._closed = True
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
        with self._state_lock:
            ending = self._ending
        return SessionState(ending=ending, barge_ins=self._barge_ins,
                            played_level=self._played_level_now())

    def _submit(self, kind: Kind, sender: Sender) -> None:
        outbox = self._outbox
        if outbox is None:
            self._attempt(lambda: sender(lambda: None))
            return
        turn: list[tuple[Kind, Sender]] | None = getattr(self._turn_local, "turn", None)
        if turn is not None:
            turn.append((kind, sender))
            return
        accepted = outbox.submit(kind, lambda: sender(lambda: None))
        if not accepted and not outbox.is_closed:
            self._outbound_failed()

    def _control_sender(self, epoch: int | None, operation: Callable[[], None]) -> Sender:
        def send(ensure_started: Callable[[], None]) -> None:
            if epoch is not None and self._epoch() != epoch:
                return
            ensure_started()
            operation()
        return send

    def _turn_sender(self, begin: Callable[[], None] | None, flush: Callable[[], None] | None,
                     entries: list[tuple[Kind, Sender]]) -> Sender:
        def send_turn(ensure_unused: Callable[[], None]) -> None:
            started = False
            def ensure_started() -> None:
                nonlocal started
                if started:
                    return
                if begin is not None:
                    begin()
                started = True
            try:
                for _, entry in entries:
                    entry(ensure_started)
            finally:
                if started and flush is not None:
                    flush()
        return send_turn

    def _send_picture(self, pending: PicturePending, epoch: int,
                      ensure_started: Callable[[], None]) -> None:
        if self._epoch() != epoch or not self._pictures.can_send(pending):
            return
        ensure_started()
        if self._epoch() != epoch or not self._pictures.is_latest(pending):
            return
        self._backend.send_picture(pending.jpeg)
        self._pictures.mark_sent(pending.jpeg)

    def _record_terminal(self, call_id: str) -> bool:
        with self._state_lock:
            if call_id in self._terminal_answers:
                return False
            self._terminal_answers.append(call_id)
            if len(self._terminal_answers) > MAXIMUM_TERMINAL_ANSWERS:
                self._terminal_answers.popleft()
            return True

    def _attempt(self, operation: Callable[[], None]) -> bool:
        try:
            operation()
        except Exception:  # noqa: BLE001  a failed provider send must fail closed
            self._outbound_failed()
            return False
        return True

    def _outbound_failed(self) -> None:
        with self._state_lock:
            if self._closed or self._ending is not None:
                return
            self._ending = Reason.FAILED

    def _epoch(self) -> int:
        with self._state_lock:
            return self._cancel_epoch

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
            with self._state_lock:
                self._ending = Reason.CLOSED
        elif event.kind == EventKind.FAILED:
            with self._state_lock:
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
