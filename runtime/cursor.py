from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from . import environment, privacy
from . import target as command_target

LABEL_LIMIT = 40
DEFAULT_POINTER_MS = 180


class Pointer(Protocol):
    def glide_to(self, x: float, y: float, ms: int = DEFAULT_POINTER_MS,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        """Move the physical pointer along a visible path; False when stopped."""


class Overlay(Protocol):
    has_virtual_cursor: bool

    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> object:
        """Show a target ring over the screen."""


def overlay_has_virtual_cursor(overlay: object | None) -> bool:
    """Whether the overlay draws the agent cursor itself; a ring-only overlay does not."""
    return bool(getattr(overlay, "has_virtual_cursor", False))


class Cursor:
    def __init__(self, reader: object, overlay: Overlay | None, pointer: Callable[[], Pointer],
                 should_stop: Callable[[], bool]) -> None:
        self.reader = reader
        self.overlay = overlay
        self._pointer = pointer
        self._should_stop = should_stop
        self._physical_moved = False

    def show(self, frame: Sequence[float] | None, label: str) -> bool:
        """Show the virtual cursor at a target without touching the physical pointer."""
        if self._should_stop():
            return False
        if not privacy.targets_shown():
            return True
        if not is_usable_frame(frame):
            return not self._should_stop()
        self._emit(frame, label)
        return not self._should_stop()

    def point_at(self, frame: Sequence[float] | None, label: str) -> bool:
        """Show the target and glide the pointer when the overlay has no virtual cursor."""
        self._physical_moved = False
        if self._should_stop():
            return False
        if not privacy.targets_shown():
            return True
        if not is_usable_frame(frame):
            return not self._should_stop()
        self._emit(frame, label)
        if command_target.is_target_behind(self.reader):
            return not self._should_stop()
        if overlay_has_virtual_cursor(self.overlay):
            return not self._should_stop()
        return self._glide(frame)

    def ensure_physical(self, frame: Sequence[float] | None) -> bool:
        """Move the physical pointer when a native gesture still needs it."""
        if self._should_stop():
            return False
        if not privacy.targets_shown():
            return True
        if not is_usable_frame(frame) or self._physical_moved:
            return not self._should_stop()
        if command_target.is_target_behind(self.reader):
            return not self._should_stop()
        return self._glide(frame)

    def cancel(self) -> None:
        """Reset the cursor after a stop or end while independent marks keep their expiry."""
        self._physical_moved = False

    def _emit(self, frame: Sequence[float], label: str) -> None:
        if self.overlay is not None:
            self.overlay.ring(list(frame), (label or "")[:LABEL_LIMIT])

    def _glide(self, frame: Sequence[float]) -> bool:
        from .fast import config

        configuration = config().get("pointer") or {}
        if not configuration.get("animate", True) or environment.variable("POINTER") == "0":
            return not self._should_stop()
        self._physical_moved = True
        done = self._pointer().glide_to(
            frame[0] + frame[2] / 2, frame[1] + frame[3] / 2,
            int(configuration.get("ms", DEFAULT_POINTER_MS)), should_stop=self._should_stop)
        return bool(done) and not self._should_stop()


class CursorActions:
    _agent_cursor: Cursor

    def cancel_cursor(self) -> None:
        """Cancel the visible agent cursor after a stop or end."""
        self._agent_cursor.cancel()

    def _point_at(self, el, snap=None) -> bool:
        """Show the target cursor without blocking; glide the pointer only without a virtual cursor."""
        self._reveal(el, snap)
        return self._agent_cursor.point_at(el.frame, el.label)

    def _pointer_to(self, el) -> bool:
        return self._agent_cursor.ensure_physical(el.frame)


def cancel_executor(executor: object) -> None:
    """Cancel the cursor of an executor that may be absent."""
    cancel = getattr(executor, "cancel_cursor", None)
    if callable(cancel):
        cancel()


def is_usable_frame(frame: Sequence[float] | None) -> bool:
    """Whether a frame can place the cursor on the screen."""
    return bool(frame) and len(frame) >= 4 and frame[2] > 0 and frame[3] > 0
