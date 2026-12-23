from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from threading import Lock
from weakref import ReferenceType, ref

from . import clickmark, environment, pipeline, surface, vision
from .actions import Action
from .axtree import Element, Snapshot
from .clicktrail import ClickTrail
from .closer import asked as closer
from .lookidentity import (BUDGET_SPENT, IDENTITY_CHANGED, MISSED, NOT_CAPTURED, NOT_PERMITTED, WINDOW_ROLE, Gate,
                           Phases, TakeTiming, _render, _shown, holds)
from .picturebudget import (PictureBudget, PictureContext, always as always, capture_context,
                            is_enabled as is_enabled, still_matches, take_context)
from .looksaid import (ALL_TAKEN as ALL_TAKEN, ATTACHED as ATTACHED, MENU_IS_LISTED as MENU_IS_LISTED,
                       NOT_TAKEN as NOT_TAKEN, TURNED_OFF as TURNED_OFF, outcome as outcome, refusal as refusal)
from .pictureencoding import (JPEG_QUALITY as JPEG_QUALITY, Picture as Picture, marked as marked,
                              marked_copy as _marked_copy, render_picture as _picture)
from .perception.capture import view_of
from .picturescreen import CapturedScreen, PictureScreen, Screen
from .sight import alone as alone, sight_prompt as sight_prompt

NOT_SENT = "send"


def is_needed(snap: Snapshot) -> bool:
    """Whether a surface or sparse accessibility read needs a picture."""
    has_surface = any(e.kind == surface.SURFACE_KIND and e.role != WINDOW_ROLE for e in snap.elements)
    return has_surface or vision.needed(snap)


def model() -> str:
    """The configured model for turns with pictures."""
    from .fast import config
    return environment.variable("LOOK_MODEL") or str((config().get("look") or {}).get("model") or "")


def is_of_a_surface(snap: Snapshot, picture: Picture) -> bool:
    """Whether the picture shows a drawing surface of a page, not a whole window."""
    return any(e.kind == surface.SURFACE_KIND and e.role != WINDOW_ROLE for e in snap.elements if e.id == picture.element_id)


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
        self.screen, self.budget = screen, budget
        self.prepare = prepare
        self._pending: dict[int, _Pending] = {}
        self._cached: _Cached | None = None
        self._mark: int | None = None
        self.last_click: clickmark.ClickMark | None = None
        self.last_sent: tuple[Picture, PictureContext | None] | None = None
        self._trail = ClickTrail()
        self._closer: closer.Asked | None = None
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
            self._cached = self.last_click = self.last_sent = None

    def discard_reuse(self) -> None:
        """Force the next turn to capture again after visual invalidation."""
        with self._lock:
            self._cached = None

    def remember_click(self, snapshot: Snapshot | None, picture: Picture | None,
                       click: clickmark.PointClick | None, pressed: Action | None = None) -> bool:
        """Remember the latest successful point click to mark on the next planner picture, or clear it."""
        mark = clickmark.for_picture(snapshot, picture, click)
        with self._lock:
            self.last_click = mark
        if (kept := mark or clickmark.for_control(snapshot, picture, pressed)) is not None:
            self._trail.clicked(kept, snapshot)

        return mark is not None

    def look_closer(self, action: Action, snapshot: Snapshot, picture: Picture | None) -> bool:
        """Remember the part of the window that a look names, for the next picture; a look always gets a picture."""
        self._closer = closer.Asked.of(action, snapshot, picture)

        return True

    def for_planner(self, snapshot: Snapshot, picture: Picture) -> Picture:
        """The planner copy of a picture: the last click, the part asked for, and what points clicked before showed."""
        context = take_context(snapshot)
        with self._lock:
            click, self.last_click, self.last_sent = self.last_click, None, (closer.without(picture), context)
            self._closer = None
        spot, strip = clickmark.spot_in(click, context, picture), self._trail.under(picture, context, snapshot)
        if spot is None and strip is None and picture.closer is None:
            return picture

        return replace(_marked_copy(picture, spot, closer.under(picture, strip)), has_trail=strip is not None,
                       closer=picture.closer, closer_note=picture.closer_note)

    def take_reusing(self, snapshot: Snapshot, heard: tuple | None = None) -> Picture | None:
        """Take a picture for this round, again if one missed, or the last one when the app reported no change."""
        reused = self._reuse(snapshot, heard)
        if reused is not None:
            return reused

        picture = self.take(snapshot)
        if picture is None and self.failure in MISSED:
            picture = self.take(snapshot)
        if picture is not None and heard is not None:
            self._mark = heard[1]

        return picture

    def _reuse(self, snapshot: Snapshot, heard: tuple | None) -> Picture | None:
        cached = self._cached
        watch, _ = heard if heard is not None else (None, None)
        if (cached is None or watch is None or self._mark is None or self._closed
                or self._closer or cached.picture.closer_note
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
        self._trail.see(entry.picture, entry.context)

        return True

    def _is_allowed(self, changed: Callable[[], bool] | None) -> bool:
        return Gate(self.screen, self._closed, changed).allows()

    def _matches(self, context: PictureContext, changed: Callable[[], bool] | None) -> bool:
        started = time.perf_counter()
        allowed = holds(context, Gate(self.screen, self._closed, changed))
        self._phases.verify_seconds += time.perf_counter() - started

        return allowed

    def _take_captured(self, snapshot: Snapshot, context: PictureContext,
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

        observation = view_of(captured) if isinstance(screen, PictureScreen) else None

        def encode() -> Picture:
            encode_started = time.perf_counter()
            picture = self.prepare(captured.image, captured.frame, shown, started)
            picture = self._closer.added_to(picture, captured, shown, context) if self._closer else picture
            self._phases.encode_seconds += time.perf_counter() - encode_started

            return replace(picture, observation=observation) if observation is not None else picture

        prepared, is_safe = pipeline.overlap(
            encode,
            lambda: self._is_allowed(changed) and screen.is_safe_text(captured),
        )
        if not is_safe or not self._matches(context, changed):
            return None

        return prepared, shown if is_added else None

    def _take_grabbed(self, snapshot: Snapshot, context: PictureContext,
                      changed: Callable[[], bool] | None) -> tuple[Picture, Element | None] | None:
        def grab(pid: int) -> tuple[object, list[float] | None]:
            if pid != context.pid:
                return None, None

            started = time.perf_counter()
            image, frame = self.screen.grab(context)
            self._phases.capture_seconds += time.perf_counter() - started

            return (image, frame) if image is not None and self._matches(context, changed) else (None, None)

        return _render(snapshot, context, grab, self._phases)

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
            if context is None or not self._matches(context, changed):
                self.failure = IDENTITY_CHANGED
                return None

            if self._closed or not self.budget.count() or not self._is_allowed(changed):
                self.failure = BUDGET_SPENT if self.budget.is_spent else NOT_PERMITTED
                return None

            if isinstance(self.screen, CapturedScreen):
                taken = self._take_captured(snapshot, context, changed)
            else:
                taken = self._take_grabbed(snapshot, context, changed)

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
