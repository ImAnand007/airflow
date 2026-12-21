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
    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> object:
        """Show a target ring over the screen."""

    def clear(self) -> object:
        """Remove every mark and cursor from the overlay."""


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
        """Show the target and glide the physical pointer only when no overlay exists."""
        self._physical_moved = False
        if self._should_stop():
            return False
        if not privacy.targets_shown():
            return True
        if not is_usable_frame(frame):
            return not self._should_stop()
        self._emit(frame, label)
        if self.overlay is not None or command_target.is_target_behind(self.reader):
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
        """Cancel the visible cursor and clear the overlay after a stop or end."""
        self._physical_moved = False
        if self.overlay is not None:
            self.overlay.clear()

    def _emit(self, frame: Sequence[float], label: str) -> None:
        if self.overlay is not None:
            self.overlay.ring(list(frame), (label or "")[:LABEL_LIMIT])

    def _glide(self, frame: Sequence[float]) -> bool:
        from .fast import config

        cfg = config().get("pointer") or {}
        if not cfg.get("animate", True) or environment.variable("POINTER") == "0":
            return not self._should_stop()
        self._physical_moved = True
        done = self._pointer().glide_to(
            frame[0] + frame[2] / 2, frame[1] + frame[3] / 2,
            int(cfg.get("ms", DEFAULT_POINTER_MS)), should_stop=self._should_stop)
        return bool(done) and not self._should_stop()


def cancel_executor(executor: object) -> None:
    """Cancel the cursor of an executor that may be absent."""
    cancel = getattr(executor, "cancel_cursor", None)
    if callable(cancel):
        cancel()


def is_usable_frame(frame: Sequence[float] | None) -> bool:
    """Whether a frame can place the cursor on the screen."""
    return bool(frame) and len(frame) >= 4 and frame[2] > 0 and frame[3] > 0
