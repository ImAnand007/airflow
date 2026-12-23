from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from . import wire
from .state_events import StateEvents

if TYPE_CHECKING:
    from .guide.gate import Guide

CHECKING = "checking"
GUIDING = "guiding"


class StatusFlags:
    """The checking and guiding flags that ride the current state record."""

    def __init__(self, events: StateEvents, send: Callable[[object, Callable[[], bool] | None], bool],
                 background: Callable[[], str | None]) -> None:
        self._events = events
        self._send = send
        self._background = background
        self.value = "idle"
        self._checking = False
        self._guiding = False
        self._spent: wire.Spent | None = None
        self._has_failed = False

    def build(self, value: str) -> wire.State:
        """The state record for a value, with its background app, its flags and how the command that ended went."""
        app = self._background()

        return wire.State(value,
                          background=wire.Background(app) if app else None,
                          checking=True if self._checking else None,
                          guiding=True if self._guiding else None, spent=self._spent,
                          failed=True if self._has_failed else None)

    def enter(self, value: str, spent: wire.Spent | None = None, has_failed: bool = False) -> None:
        """Move to a new state value and publish it; an idle state ends guiding by itself."""
        self.value, self._spent, self._has_failed = value, spent, has_failed
        if value == "idle":
            self._guiding = False

        self._publish()

    def change(self, *, checking: bool | None = None, guiding: bool | None = None) -> None:
        """Set a flag and publish each change on the current state, unless events are held back."""
        if self._events.is_suppressed():
            return

        if checking is not None and checking != self._checking:
            self._checking = checking
            self._publish()
        if guiding is not None and guiding != self._guiding:
            self._guiding = guiding
            self._publish()

    def clear(self) -> None:
        """Drop both flags and publish the drop, as a cancel or a stop does."""
        if not (self._checking or self._guiding):
            return

        self._checking = self._guiding = False
        self._publish()

    def _publish(self) -> None:
        self._events.emit_service(self.value, self.build, self._send)


class StatusNotice:
    """Report the checking and guiding flags of the live command to the client."""

    guide: Guide
    notify: Callable[..., None]

    def _tell_checking(self, is_checking: bool) -> None:
        """Tell the client that a judge request for the current task is in flight."""
        self.notify(CHECKING, value=is_checking)

    def _guide_reply(self, text: str, lang: str, cloud: object | None = None) -> None:
        """Put guide mode on this reply and tell the client when the reply guides."""
        if self.guide.set(text, lang, cloud):
            self.notify(GUIDING, value=True)
