from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from weakref import ReferenceType, ref

from . import clickmark, environment, pipeline, surface, vision
from .axtree import Element, Snapshot
from .lookidentity import (BUDGET_SPENT, IDENTITY_CHANGED, NOT_CAPTURED, NOT_PERMITTED, WINDOW_ROLE, Gate,
                           Phases, TakeTiming, _render, _shown, holds)
from .picturebudget import (PictureBudget, PictureContext, always as always, capture_context,
                            is_enabled as is_enabled, still_matches, take_context)
from .pictureencoding import JPEG_QUALITY as JPEG_QUALITY, Picture as Picture, marked as marked
from .pictureencoding import PictureFrame as _PictureFrame, render_picture as _picture, render_with as _render_with
from .picturescreen import CapturedScreen, Screen

# A picture of the window in front goes with every turn of a picture-capable planner; its names
# are still used whenever the target has one (data/prompts/planner.txt).
POINT_VERBS = ("press", "open", "menu")
TURNED_OFF = "looking at the screen is turned off: work with the list, or tell the user what cannot be found"
ATTACHED = "a picture is attached to this turn"
NOT_TAKEN = "the screen could not be pictured: work with the list, or tell the user what cannot be found"
NOT_SENT = "send"
_SIGHT_PROMPT: str | None = None


def is_needed(snap: Snapshot) -> bool:
    """Whether what is in front can only be worked on by seeing it: a surface with no names inside
    (a whiteboard, a window that is one picture), or a window that describes almost nothing. Decided
    from the read alone, before any picture is taken; every other window is never looked at unless
    the planner asks."""
    return any(e.kind == surface.SURFACE_KIND for e in snap.elements) or vision.needed(snap)


def model() -> str:
    """The model a turn with a picture is given to, when it is not the planner's own ("" then):
    placing a click needs a model that reads a point off a picture exactly."""
    from .fast import config
    return environment.variable("LOOK_MODEL") or str((config().get("look") or {}).get("model") or "")


def sight_prompt() -> str:
    """The instructions of a turn that works by sight alone: a few lines instead of the planner's
    whole page, because the first line of the reply comes sooner after a short one."""
    global _SIGHT_PROMPT
    if _SIGHT_PROMPT is None:
        from .axtree import ROOT
        with open(os.path.join(ROOT, "data", "prompts", "sight.txt"), encoding="utf-8") as f:
            _SIGHT_PROMPT = f.read().strip()
    return _SIGHT_PROMPT


def alone(snap: Snapshot, picture: Picture) -> Snapshot:
    """The read with nothing in it but what the picture shows: all a turn by sight is told of."""
    return Snapshot(app=snap.app, window=snap.window, elements=[e for e in snap.elements if e.id == picture.element_id])


def is_of_a_surface(snap: Snapshot, picture: Picture) -> bool:
    """Whether the picture shows a drawing surface of a page, not a whole window."""
    shown = next((e for e in snap.elements if e.id == picture.element_id), None)
    return shown is not None and shown.kind == surface.SURFACE_KIND and shown.role != WINDOW_ROLE


def take(snap: Snapshot, grab: Callable[[int], tuple[object, list[float] | None]],
         allowed: Callable[[], bool]) -> Picture | None:
    """Render an injected capture. Only PictureRequest can authorize it for sending."""
    context = capture_context(snap)
    if context is None or not allowed():
        return None

    rendered = _render(snap, context, lambda pid: grab(pid) if allowed() else (None, None))
    if rendered is None or not allowed():
        return None

    picture, added = rendered
    if added is not None:
        snap.add([added])

    return picture


@dataclass(frozen=True)
class _Pending:
    picture: ReferenceType[Picture]
    context: PictureContext
    changed: Callable[[], bool] | None


@dataclass(frozen=True)
class _Cached:
    picture: Picture
    context: PictureContext
    added: Element | None


class PictureRequest:
    def __init__(self, screen: Screen, budget: PictureBudget,
                 prepare: Callable[[object, list[float], Element, float], Picture] = _picture) -> None:
        self.screen = screen
        self.budget = budget
        self.prepare = prepare
        self._pending: dict[int, _Pending] = {}
        self._cached: _Cached | None = None
        self._mark: int | None = None
        self._click: clickmark.ClickMark | None = None
        self._lock = Lock()
        self._closed = False
        self._phases = Phases()
        self.failure = NOT_CAPTURED
        self.timings: list[TakeTiming] = []

    def close(self) -> None:
        """Invalidate speculative captures left over from this request."""
        with self._lock:
            self._closed = True
            self._pending.clear()
            self._cached = self._click = None

    def remember_click(self, snapshot: Snapshot, picture: Picture,
                       click: clickmark.PointClick | None) -> bool:
        """Remember the latest successful point click to mark on the next picture, or clear it."""
        mark = clickmark.for_picture(snapshot, picture, click)
        with self._lock:
            self._click = mark

        return mark is not None

    def take_reusing(self, snapshot: Snapshot, heard: tuple | None = None) -> Picture | None:
        """Take a picture for this round, or the last one when the app has reported no change."""
        reused = self._reuse(snapshot, heard)
        if reused is not None:
            return reused

        picture = self.take(snapshot)
        if picture is not None and heard is not None:
            self._mark = heard[1]

        return picture

    def _reuse(self, snapshot: Snapshot, heard: tuple | None) -> Picture | None:
        cached = self._cached
        watch, _ = heard if heard is not None else (None, None)
        if (cached is None or watch is None or self._mark is None or self._closed
                or not self.screen.is_enabled() or watch.changed_since(self._mark)
                or not still_matches(snapshot, cached.context)):
            return None
        if cached.added is not None:
            snapshot.add([cached.added])

        return cached.picture if self._remember(cached, None) else None

    def _remember(self, entry: _Cached, changed: Callable[[], bool] | None) -> bool:
        with self._lock:
            if self._closed:
                return False

            self._pending[id(entry.picture)] = _Pending(ref(entry.picture), entry.context, changed)
            self._cached = entry
            return True

    def _is_allowed(self, changed: Callable[[], bool] | None) -> bool:
        return Gate(self.screen, self._closed, changed).allows()

    def _matches(self, context: PictureContext, changed: Callable[[], bool] | None) -> bool:
        started = time.perf_counter()
        allowed = holds(context, Gate(self.screen, self._closed, changed))
        self._phases.verify_seconds += time.perf_counter() - started

        return allowed

    def _take_captured(self, snapshot: Snapshot, context: PictureContext, click: clickmark.ClickMark | None,
                       changed: Callable[[], bool] | None) -> tuple[Picture, Element | None] | None:
        screen = self.screen
        started = time.perf_counter()
        captured = screen.capture(context)
        self._phases.capture_seconds += time.perf_counter() - started
        if captured is None or not self._is_allowed(changed):
            return None

        shown, is_added = _shown(snapshot, captured.frame)
        if not self._is_allowed(changed):
            return None

        def encode() -> Picture:
            encode_started = time.perf_counter()
            frame = _PictureFrame(captured.image, captured.frame, shown, started)
            picture = _render_with(self.prepare, frame, click)
            self._phases.encode_seconds += time.perf_counter() - encode_started

            return picture

        prepared, is_safe = pipeline.overlap(
            encode,
            lambda: self._is_allowed(changed) and screen.is_safe_text(captured),
        )
        if not is_safe or not self._matches(context, changed):
            return None

        return prepared, shown if is_added else None

    def _take_grabbed(self, snapshot: Snapshot, context: PictureContext, click: clickmark.ClickMark | None,
                      changed: Callable[[], bool] | None) -> tuple[Picture, Element | None] | None:
        def grab(pid: int) -> tuple[object, list[float] | None]:
            if pid != context.pid:
                return None, None

            started = time.perf_counter()
            image, frame = self.screen.grab(context)
            self._phases.capture_seconds += time.perf_counter() - started

            return (image, frame) if image is not None and self._matches(context, changed) else (None, None)

        started = time.perf_counter()
        image, frame = grab(context.pid)
        if image is None or not frame:
            return None

        shown, is_added = _shown(snapshot, frame)
        encode_started = time.perf_counter()
        picture = _picture(image, frame, shown, started, click)
        self._phases.encode_seconds += time.perf_counter() - encode_started

        return picture, shown if is_added else None

    def take(self, snapshot: Snapshot, changed: Callable[[], bool] | None = None) -> Picture | None:
        """Reserve before grabbing and release only pictures that pass both fresh reads."""
        self.failure = NOT_CAPTURED
        self._phases = Phases()
        try:
            return self._take(snapshot, changed)
        finally:
            self.timings.append(self._phases.timing())

    def _take(self, snapshot: Snapshot, changed: Callable[[], bool] | None) -> Picture | None:
        if self._closed or self.budget.is_spent:
            self.failure = BUDGET_SPENT if self.budget.is_spent else NOT_PERMITTED
            return None

        try:
            if not self._is_allowed(changed):
                self.failure = NOT_PERMITTED
                return None

            context = take_context(snapshot)
            with self._lock:
                click, self._click = self._click, None
            click = click if click is not None and clickmark.identity_matches(click, context) else None
            if context is None or not self._matches(context, changed):
                self.failure = IDENTITY_CHANGED
                return None

            if self._closed or not self.budget.count() or not self._is_allowed(changed):
                self.failure = BUDGET_SPENT if self.budget.is_spent else NOT_PERMITTED
                return None

            if isinstance(self.screen, CapturedScreen):
                taken = self._take_captured(snapshot, context, click, changed)
            else:
                taken = self._take_grabbed(snapshot, context, click, changed)

            if taken is None or not self._is_allowed(changed):
                return None

            picture, added = taken
        except Exception:  # A failed host read cannot establish picture provenance.
            return None

        if added is not None:
            snapshot.add([added])

        return picture if self._remember(_Cached(picture, context, added), changed) else None

    def ok_to_send(self, snapshot: Snapshot, picture: Picture) -> bool:
        """Consume this request's exact picture once and verify it at the planner boundary."""
        with self._lock:
            pending = self._pending.pop(id(picture), None)

        if not pending or pending.picture() is not picture:
            return False

        try:
            if not self._is_allowed(pending.changed) or not still_matches(snapshot, pending.context):
                return False

            return self._matches(pending.context, pending.changed)
        except Exception:  # Host failures must never authorize a send.
            return False


def why_not_taken(pictures: PictureRequest) -> str:
    """A short code for a wanted picture that was not taken, for the session report."""
    if not pictures.screen.is_enabled():
        return NOT_PERMITTED

    return pictures.failure
