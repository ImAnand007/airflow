from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from . import surface
from .axtree import Element, Snapshot
from .picturebudget import PictureContext, still_matches, strict
from .pictureencoding import Picture, render_picture
from .picturescreen import IdentityScreen, Screen

IDENTITY_CHANGED = "identity"
NOT_PERMITTED = "permission"
BUDGET_SPENT = "budget"
NOT_CAPTURED = "capture"
MISSED = frozenset({IDENTITY_CHANGED, NOT_CAPTURED})     # what a second try may well not meet again
MILLISECONDS_PER_SECOND = 1e3
WINDOW_ROLE = "AXWindow"


@dataclass(frozen=True)
class TakeTiming:
    verify_ms: float
    capture_ms: float
    encode_ms: float

    @property
    def total_ms(self) -> float:
        """The whole take, in milliseconds."""
        return round(self.verify_ms + self.capture_ms + self.encode_ms, 1)


@dataclass
class Phases:
    verify_seconds: float = 0.0
    capture_seconds: float = 0.0
    encode_seconds: float = 0.0

    def timing(self) -> TakeTiming:
        """The measured phases of one take, in milliseconds."""
        return TakeTiming(in_milliseconds(self.verify_seconds), in_milliseconds(self.capture_seconds),
                          in_milliseconds(self.encode_seconds))


def in_milliseconds(seconds: float) -> float:
    """A duration in seconds, rounded to one place, in milliseconds."""
    return round(seconds * MILLISECONDS_PER_SECOND, 1)


class Gate:
    """The consent and stop state of one check, resolved once so a take asks the screen fewer times."""

    def __init__(self, screen: Screen, is_closed: bool, changed: Callable[[], bool] | None = None) -> None:
        self.screen = screen
        self.is_closed = is_closed
        self.changed = changed
        self.is_enabled = screen.is_enabled()

    def allows(self) -> bool:
        """Whether the request may still capture or send the picture right now."""
        if self.is_closed or not self.is_enabled:
            return False

        return not (self.changed is not None and self.changed())


def holds(context: PictureContext, gate: Gate) -> bool:
    """Verify the exact process, window and document, cheaply while `strict` is off.

    With strict on, a full fresh read is compared, its content count included. With it off, the
    screen names the front process, window and document with targeted calls; a screen that cannot
    is verified by a fresh read instead.
    """
    if not gate.allows():
        return False

    screen = gate.screen
    if strict() or not isinstance(screen, IdentityScreen):
        current = screen.read()
        if current is None or not still_matches(current, context):
            return False
    elif not screen.identity_holds(context):
        return False

    return gate.allows()


def _shown(snap: Snapshot, window_frame: list) -> tuple[Element, bool]:
    """The element a picture is of: the window's surface, else a whole-window element added to it."""
    found = surface.unique(snap)
    if found is not None:
        return found, False

    window = Element(id=len(snap.elements) + 1, role=WINDOW_ROLE, kind=surface.SURFACE_KIND,
                     label=surface.window_label(window_frame), frame=[float(v) for v in window_frame], seen=True)

    return window, True


def _render(snap: Snapshot, context: PictureContext,
            grab: Callable[[int], tuple[object, list[float] | None]], phases: Phases | None = None
            ) -> tuple[Picture, Element | None] | None:
    """Render an injected grab of the context's window, timing the encoding when asked."""
    started = time.perf_counter()
    image, frame = grab(context.pid)
    if image is None or not frame:
        return None

    surface_element, is_added = _shown(snap, frame)
    encode_started = time.perf_counter()
    picture = render_picture(image, frame, surface_element, started)
    if phases is not None:
        phases.encode_seconds += time.perf_counter() - encode_started

    return picture, surface_element if is_added else None
