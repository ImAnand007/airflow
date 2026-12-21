from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from . import environment, hitcheck, privacy
from . import target as command_target
from .result import Result, STALE, STOPPED
from .snapshot import Element, Snapshot

LABEL_LIMIT = 40
DEFAULT_POINTER_MS = 180
POINT_TARGET_SIZE = 24.0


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


def _pointer_configuration() -> Mapping[str, object]:
    from .fast import config

    return config().get("pointer") or {}


class Cursor:
    def __init__(self, reader: object, overlay: Overlay | None, pointer: Callable[[], Pointer],
                 should_stop: Callable[[], bool],
                 configuration: Callable[[], Mapping[str, object]] | None = None) -> None:
        self.reader = reader
        self.overlay = overlay
        self._pointer = pointer
        self._should_stop = should_stop
        self._configuration = configuration or _pointer_configuration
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

    def show_point(self, x: float, y: float, label: str) -> bool:
        """Show the virtual cursor at a resolved point without touching the physical pointer."""
        half = POINT_TARGET_SIZE / 2

        return self.show([x - half, y - half, POINT_TARGET_SIZE, POINT_TARGET_SIZE], label)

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

    def is_stopped(self) -> bool:
        """Whether the action has been stopped."""
        return self._should_stop()

    def ensure_physical(self, frame: Sequence[float] | None) -> bool:
        """Move the physical pointer when a native gesture still needs it."""
        if self._should_stop():
            return False
        if self.overlay is None:
            return True
        if not privacy.targets_shown():
            return True
        if not is_usable_frame(frame) or self._physical_moved:
            return not self._should_stop()
        if command_target.is_target_behind(self.reader):
            return not self._should_stop()
        return self._glide(frame)

    def _emit(self, frame: Sequence[float], label: str) -> None:
        if self.overlay is not None:
            self.overlay.ring(list(frame), (label or "")[:LABEL_LIMIT])

    def _glide(self, frame: Sequence[float]) -> bool:
        configuration = self._configuration()
        if not configuration.get("animate", True) or environment.variable("POINTER") == "0":
            return not self._should_stop()
        self._physical_moved = True
        done = self._pointer().glide_to(
            frame[0] + frame[2] / 2, frame[1] + frame[3] / 2,
            int(configuration.get("ms", DEFAULT_POINTER_MS)), should_stop=self._should_stop)

        return bool(done) and not self._should_stop()


class CursorActions(ABC):
    _agent_cursor: Cursor

    @abstractmethod
    def _reveal(self, element: Element, snapshot: Snapshot | None = None) -> None:
        """Bring a target into view and refresh its frame."""

    @abstractmethod
    def _front_same(self, snapshot: Snapshot | None) -> bool:
        """Whether the screen a read was taken from is still the destination."""

    def _hit_verifies(self, element: Element, x: float, y: float, snapshot: Snapshot | None) -> bool:
        """A hit-test agrees with the snapshot element at (x, y)."""
        return hitcheck.hit_verifies(self._agent_cursor.reader, element, x, y, snapshot)

    def _point_destination_refused(self, snapshot: Snapshot | None, line: str) -> Result | None:
        """The stop or stale result after placing the point cursor, None when dispatch may go on."""
        if self._agent_cursor.is_stopped():
            return Result(STOPPED, line)
        if not self._front_same(snapshot):
            return Result(STALE, line, "the window or tab changed before the click")

        return None

    def _point_at(self, element: Element, snapshot: Snapshot | None = None) -> bool:
        """Show the target cursor without blocking; glide the pointer only without a virtual cursor."""
        self._reveal(element, snapshot)

        return self._agent_cursor.point_at(element.frame, element.label)

    def _pointer_to(self, element: Element) -> bool:
        return self._agent_cursor.ensure_physical(element.frame)


def is_usable_frame(frame: Sequence[float] | None) -> bool:
    """Whether a frame can place the cursor on the screen."""
    return bool(frame) and len(frame) >= 4 and frame[2] > 0 and frame[3] > 0
