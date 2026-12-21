from __future__ import annotations

from .enums import EventKind
from .openaiwire import Decoded
from .schema import RealtimeEvent

MAXIMUM_TOOLS_PER_RESPONSE = 64


class Responses:
    def __init__(self) -> None:
        self.cancelled = False
        self._open = False
        self._requested = False
        self._awaiting_start = False
        self._active = False
        self._pending: set[str] = set()
        self._cancelling = False
        self._resume_after_cancel = False
        self._tools: list[RealtimeEvent] = []

    def begin(self) -> None:
        """Group outputs until the caller finishes handling one poll."""
        self._open = True

    def finish(self) -> None:
        """End a local batch without lifting a previous cancellation."""
        self._open = False

    def cancel(self) -> None:
        """Suppress continuations until a new server response or user message."""
        self._resume_after_cancel = False
        self._cancelling = True
        self.cancelled = True
        self._requested = False
        self._pending.clear()
        self._tools.clear()

    def user_message(self) -> None:
        """Resume on an explicit user message."""
        self._resume_after_cancel = self._cancelling and (self._active or self._awaiting_start)
        self.cancelled = False

    def observe(self, decoded: Decoded) -> None:
        """Track generation on the server independently of local batches."""
        if decoded.cancel_idle and self._cancelling:
            self._cancelling = False
            if self.cancelled:
                self._awaiting_start = False
        if decoded.overlap:
            self._requested = not self.cancelled
            self._awaiting_start = False
            self._active = True
        if decoded.is_response_created:
            if not self._cancelling and not self._awaiting_start and not self._active:
                self.cancelled = False
            self._active = True
            self._awaiting_start = False
        if decoded.is_response_done:
            self._cancelling = self._active = self._awaiting_start = False
            if not decoded.completed and not self._resume_after_cancel:
                self.cancelled = True
                self._requested = False
            self._resume_after_cancel = False

    def ready(self, decoded: Decoded) -> tuple[RealtimeEvent, ...]:
        """Release arguments only once an active response completed successfully."""
        interrupted = self._cancelling
        self.observe(decoded)
        if decoded.is_tool and self._active:
            if len(self._tools) >= MAXIMUM_TOOLS_PER_RESPONSE:
                return (RealtimeEvent(EventKind.FAILED),)
            self._tools.extend(decoded.events)
            return ()
        if decoded.is_response_done:
            calls, self._tools = self._tools, []
            if decoded.completed and not interrupted and not self.cancelled:
                return (*calls, *decoded.events)
        if decoded.is_tool and self.cancelled:
            return tuple(event for event in decoded.events if event.kind == EventKind.TOOL_CALL)
        return decoded.events

    def accept(self, event: RealtimeEvent) -> bool:
        """Keep active calls pending until their asynchronous tools answer."""
        if event.kind == EventKind.TOOL_CALL and not self.cancelled:
            if event.call_id in self._pending:
                return False
            self._pending.add(event.call_id)
        return not (self.cancelled and event.kind in (EventKind.AUDIO, EventKind.SAID))

    def sent_item(self, call_id: str = "") -> None:
        """Schedule a single continuation for all outstanding items."""
        self._pending.discard(call_id)
        self._requested = not self.cancelled

    def take_request(self) -> bool:
        """Reserve the continuation only when it can safely be sent."""
        if self._open or self._active or self._awaiting_start or self._pending or not self._requested:
            return False
        self._requested = False
        self._awaiting_start = True
        return True
