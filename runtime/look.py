from __future__ import annotations

import base64
import io
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from weakref import ReferenceType, ref

from . import environment, pipeline
from . import pixels, surface, vision
from .axtree import Element, Snapshot
from .picturebudget import PictureBudget, PictureContext, capture_context, recheck_before_sending
from .picturescreen import CapturedScreen, Screen
from .rulers import draw_rulers

# Everything is done on the names of controls, with no picture taken: that is what makes it fast.
# A picture is taken for one turn of the planner, and only then: when the window says almost
# nothing about itself, or when the planner asks for it with `look`.
POINT_VERBS = ("press", "open", "menu")
JPEG_QUALITY = 70
TURNED_OFF = "looking at the screen is turned off: work with the list, or tell the user what cannot be found"
ATTACHED = "a picture is attached to this turn"
NOT_TAKEN = "the screen could not be pictured: work with the list, or tell the user what cannot be found"
WINDOW_ROLE = "AXWindow"
_SIGHT_PROMPT: str | None = None


@dataclass(frozen=True)
class Picture:
    data_url: str
    element_id: int      # the element whose top-left corner the picture's points are counted from
    width: int
    height: int
    ms: float

    def note(self) -> str:
        """What the planner is told about the picture it is given."""
        return (f"The attached picture shows element #{self.element_id} as it is now, {self.width} points wide and "
                f"{self.height} high. The red numbers on its top and left edges count points from its top-left corner, and a faint line crosses it every 50 points: "
                f"read a place off them and act on it with press #{self.element_id} x y, open #{self.element_id} x y, "
                f"menu #{self.element_id} x y or drag #{self.element_id} x1 y1 x2 y2.")


def is_needed(snap: Snapshot) -> bool:
    """Whether what is in front can only be worked on by seeing it: a surface with no names inside
    (a whiteboard, a window that is one picture), or a window that describes almost nothing. Decided
    from the read alone, before any picture is taken; every other window is never looked at unless
    the planner asks."""
    return any(e.kind == surface.SURFACE_KIND for e in snap.elements) or vision.needed(snap)


def is_enabled() -> bool:
    """Whether a picture may be taken for the planner: the environment for one run, else the
    person's saved choice, else the shipped setting."""
    asked = environment.variable("LOOK")
    if asked is not None:
        return asked == "1"

    from . import preferences
    return preferences.look(False)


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


def _shown(snap: Snapshot, window_frame: list) -> tuple[Element, bool]:
    found = next((e for e in snap.elements if e.kind == surface.SURFACE_KIND and e.frame), None)
    if found is not None:
        return found, False

    window = Element(id=len(snap.elements) + 1, role=WINDOW_ROLE, kind=surface.SURFACE_KIND,
                     label=surface.window_label(window_frame), frame=[float(v) for v in window_frame], seen=True)

    return window, True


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


def _render(snap: Snapshot, context: PictureContext,
            grab: Callable[[int], tuple[object, list[float] | None]]
            ) -> tuple[Picture, Element | None] | None:
    started = time.perf_counter()
    image, frame = grab(context.pid)
    if image is None or not frame:
        return None

    shown, is_added = _shown(snap, frame)
    return _picture(image, frame, shown, started), shown if is_added else None


def _picture(whole, window_frame: list, shown: Element, started: float) -> Picture:
    part = _part_of(whole, window_frame, shown)
    _draw_rulers(part)
    return _encoded(part, shown, started)


def _part_of(whole, window_frame: list, shown: Element):
    from PIL import Image
    if isinstance(whole, Image.Image):
        return _part_of_a_pillow_image(whole, window_frame, shown)

    part = pixels.as_rgb_image(pixels.crop_in_points(whole, window_frame, shown.frame))
    return part if part.mode == "RGB" else part.convert("RGB")


def _part_of_a_pillow_image(whole, window_frame: list, shown: Element):
    from PIL import Image
    scale = whole.width / window_frame[2]
    x, y, width, height = shown.frame
    left, top = (x - window_frame[0]) * scale, (y - window_frame[1]) * scale
    crop_box = (round(left), round(top), round(left + width * scale), round(top + height * scale))
    size = (round(width), round(height))
    if getattr(whole, "height", None) is not None and crop_box == (0, 0, whole.width, whole.height):
        part = whole.resize(size, Image.LANCZOS, box=crop_box)
    else:
        part = whole.crop(crop_box).resize(size, Image.LANCZOS)
    return part if part.mode == "RGB" else part.convert("RGB")


def _draw_rulers(part) -> None:
    """Draw the planner's ruler numbers and faint grid lines on a picture."""
    draw_rulers(part)


def marked(part):
    """A Pillow picture with the numbers and the faint lines a planner reads places off, drawn on it."""
    _draw_rulers(part)
    return part


def _encoded(part, shown: Element, started: float) -> Picture:
    encoded = io.BytesIO()
    part.save(encoded, "JPEG", quality=JPEG_QUALITY)
    data_url = "data:image/jpeg;base64," + base64.b64encode(encoded.getvalue()).decode()
    return Picture(data_url, shown.id, part.width, part.height, round((time.perf_counter() - started) * 1e3, 1))


@dataclass(frozen=True)
class _Pending:
    picture: ReferenceType[Picture]
    context: PictureContext
    changed: Callable[[], bool] | None


class PictureRequest:
    def __init__(self, screen: Screen, budget: PictureBudget,
                 prepare: Callable[[object, list[float], Element, float], Picture] = _picture) -> None:
        self.screen = screen
        self.budget = budget
        self.prepare = prepare
        self._pending: dict[int, _Pending] = {}
        self._lock = Lock()
        self._closed = False

    def close(self) -> None:
        """Invalidate speculative captures left over from this request."""
        with self._lock:
            self._closed = True
            self._pending.clear()

    def _is_allowed(self, changed: Callable[[], bool] | None) -> bool:
        if self._closed or not self.screen.is_enabled():
            return False

        return not (changed and changed())

    def _matches(self, context: PictureContext, changed: Callable[[], bool] | None) -> bool:
        if not self._is_allowed(changed):
            return False

        current = self.screen.read()
        if current is None or not recheck_before_sending(current, context):
            return False

        return self._is_allowed(changed)

    def _take_captured(self, snapshot: Snapshot, context: PictureContext,
                       changed: Callable[[], bool] | None) -> tuple[Picture, Element | None] | None:
        if not self._is_allowed(changed):
            return None

        screen = self.screen
        started = time.perf_counter()
        captured = screen.capture(context)
        if captured is None or not self._is_allowed(changed):
            return None

        shown, is_added = _shown(snapshot, captured.frame)
        if not self._is_allowed(changed):
            return None

        prepared, is_safe = pipeline.overlap(
            lambda: self.prepare(captured.image, captured.frame, shown, started),
            lambda: self._is_allowed(changed) and screen.is_safe_text(captured),
        )
        if not is_safe or not self._matches(context, changed):
            return None

        return prepared, shown if is_added else None

    def _take_grabbed(self, snapshot: Snapshot, context: PictureContext,
                      changed: Callable[[], bool] | None) -> tuple[Picture, Element | None] | None:
        def grab(pid: int) -> tuple[object, list[float] | None]:
            if pid != context.pid or not self._is_allowed(changed):
                return None, None

            image, frame = self.screen.grab(context)
            return (image, frame) if image is not None and self._matches(context, changed) else (None, None)

        return _render(snapshot, context, grab)

    def take(self, snapshot: Snapshot, changed: Callable[[], bool] | None = None) -> Picture | None:
        """Reserve before grabbing and release only pictures that pass both fresh reads."""
        if self._closed or self.budget.is_spent:
            return None

        try:
            if not self._is_allowed(changed):
                return None

            context = capture_context(snapshot)
            if context is None or not self._matches(context, changed):
                return None

            if self._closed or not self.budget.count() or not self._is_allowed(changed):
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

        with self._lock:
            if self._closed:
                return None

            if added is not None:
                snapshot.add([added])

            self._pending[id(picture)] = _Pending(ref(picture), context, changed)

        return picture

    def ok_to_send(self, snapshot: Snapshot, picture: Picture) -> bool:
        """Consume this request's exact picture once and verify it at the planner boundary."""
        with self._lock:
            pending = self._pending.pop(id(picture), None)

        if not pending or pending.picture() is not picture:
            return False

        try:
            if not self._is_allowed(pending.changed) or not recheck_before_sending(snapshot, pending.context):
                return False

            return self._matches(pending.context, pending.changed)
        except Exception:  # Host failures must never authorize a send.
            return False
