from __future__ import annotations

import threading
from dataclasses import dataclass

from .enums import EventKind
from .openaiwire import Decoded
from .schema import RealtimeEvent

MAXIMUM_TOOLS_PER_RESPONSE = 64


@dataclass(frozen=True)
class Incoming:
    events: tuple[RealtimeEvent, ...]
    interrupted_calls: tuple[str, ...]
    epoch: int


class Responses:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._epoch = 0
        self._queued_epoch: int | None = None
        self._cancelled = False
        self._open = False
        self._requested = False
        self._awaiting_start = False
        self._active = False
        self._pending: set[str] = set()
        self._cancelling = False
        self._resume_after_cancel = False
        self._tools: list[RealtimeEvent] = []

    def reset(self) -> None:
        """Clear every transition for a closed session."""
        with self._lock:
            self._epoch += 1
            self._cancelled = False
            self._open = False
            self._requested = False
            self._awaiting_start = False
            self._active = False
            self._pending.clear()
            self._cancelling = False
            self._resume_after_cancel = False
            self._tools.clear()

    def begin(self) -> None:
        """Group outputs until the caller finishes handling one poll."""
        with self._lock:
            self._open = True

    def finish(self) -> None:
        """End a local batch without lifting a previous cancellation."""
        with self._lock:
            self._open = False

    def cancel(self) -> None:
        """Suppress pending calls, results and continuations until a new user message."""
        with self._lock:
            self._resume_after_cancel = False
            self._cancelling = True
            self._cancelled = True
            self._epoch += 1
            self._requested = False
            self._pending.clear()
            self._tools.clear()

    def user_message(self) -> None:
        """Resume on an explicit user message."""
        with self._lock:
            self._resume_after_cancel = self._cancelling and (self._active or self._awaiting_start)
            self._set_cancelled(False)

    def receive(self, decoded: Decoded) -> Incoming:
        """Apply one received message and classify its events under one lock."""
        with self._lock:
            ready_events = self._ready(decoded)
            emitted: list[RealtimeEvent] = []
            interrupted: list[str] = []

            for event in ready_events:
                if event.kind == EventKind.TOOL_CALL and self._cancelled:
                    interrupted.append(event.call_id)
                elif self._accept(event):
                    emitted.append(event)

            return Incoming(tuple(emitted), tuple(interrupted), self._epoch)

    def item_epoch(self) -> int:
        """Identify the stream that owns an item before its socket write."""
        with self._lock:
            return self._epoch

    def sent_item(self, call_id: str = "", *, epoch: int | None = None,
                  schedule_continuation: bool = True) -> None:
        """Forget an answered call and optionally schedule one continuation."""
        with self._lock:
            if epoch is not None and epoch != self._epoch:
                return
            self._pending.discard(call_id)
            if schedule_continuation:
                self._requested = not self._cancelled

    def ready_request_epoch(self) -> int | None:
        """Return the current epoch when a continuation could be sent right now."""
        with self._lock:
            if self._queued_epoch == self._epoch or not self._can_request():
                return None
            self._queued_epoch = self._epoch
            return self._epoch

    def take_request(self, epoch: int | None = None) -> bool:
        """Reserve the continuation only when it is still eligible."""
        with self._lock:
            if epoch is not None and epoch == self._queued_epoch:
                self._queued_epoch = None
            if epoch is not None and epoch != self._epoch:
                return False

            if not self._can_request():
                return False

            self._requested = False
            self._awaiting_start = True
            return True

    def abandon_request(self) -> None:
        """Release a reserved continuation that was cancelled before it was sent."""
        with self._lock:
            self._awaiting_start = False

    def accepts_interrupted(self, epoch: int) -> bool:
        """Whether a delayed interrupted tool answer is still current and suppressed."""
        with self._lock:
            return self._cancelled and epoch == self._epoch

    @property
    def cancelled(self) -> bool:
        """Whether pending output and continuations are suppressed."""
        with self._lock:
            return self._cancelled

    def _set_cancelled(self, value: bool) -> None:
        if self._cancelled == value:
            return

        self._cancelled = value
        self._epoch += 1

    def _can_request(self) -> bool:
        if self._cancelled or self._open or self._active or self._awaiting_start:
            return False

        return bool(self._requested) and not self._pending

    def _observe(self, decoded: Decoded) -> None:
        if decoded.cancel_idle and self._cancelling:
            self._cancelling = False
            if self._cancelled:
                self._awaiting_start = False
        if decoded.overlap:
            self._requested = not self._cancelled
            self._awaiting_start = False
            self._active = True
        if decoded.is_response_created:
            if not self._cancelling and not self._awaiting_start and not self._active:
                self._set_cancelled(False)
            self._active = True
            self._awaiting_start = False
        if decoded.is_response_done:
            self._cancelling = self._active = self._awaiting_start = False
            if not decoded.completed and not self._resume_after_cancel:
                self._set_cancelled(True)
                self._requested = False
            self._resume_after_cancel = False

    def _ready(self, decoded: Decoded) -> tuple[RealtimeEvent, ...]:
        interrupted = self._cancelling
        self._observe(decoded)
        if decoded.is_tool and self._active:
            if len(self._tools) >= MAXIMUM_TOOLS_PER_RESPONSE:
                return (RealtimeEvent(EventKind.FAILED),)
            self._tools.extend(decoded.events)
            return ()
        if decoded.is_response_done:
            calls, self._tools = self._tools, []
            if decoded.completed and not interrupted and not self._cancelled:
                return (*calls, *decoded.events)
        if decoded.is_tool and self._cancelled:
            return tuple(event for event in decoded.events if event.kind == EventKind.TOOL_CALL)
        return decoded.events

    def _accept(self, event: RealtimeEvent) -> bool:
        if event.kind == EventKind.TOOL_CALL and not self._cancelled:
            if event.call_id in self._pending:
                return False
            self._pending.add(event.call_id)
        return not (self._cancelled and event.kind in (EventKind.AUDIO, EventKind.SAID))
