from __future__ import annotations

import time
from collections.abc import Callable

from . import surface
from .axtree import Element, Snapshot
from .picturebudget import PictureContext
from .pictureencoding import Picture, render_picture

WINDOW_ROLE = "AXWindow"


def _shown(snap: Snapshot, window_frame: list) -> tuple[Element, bool]:
    """The element a picture is of: the window's surface, else a whole-window element added to it."""
    found = surface.unique(snap)
    if found is not None:
        return found, False

    window = Element(id=len(snap.elements) + 1, role=WINDOW_ROLE, kind=surface.SURFACE_KIND,
                     label=surface.window_label(window_frame), frame=[float(v) for v in window_frame], seen=True)

    return window, True


def _render(snap: Snapshot, context: PictureContext,
            grab: Callable[[int], tuple[object, list[float] | None]]
            ) -> tuple[Picture, Element | None] | None:
    """Render an injected grab of the context's window."""
    started = time.perf_counter()
    image, frame = grab(context.pid)
    if image is None or not frame:
        return None

    shown, is_added = _shown(snap, frame)
    return render_picture(image, frame, shown, started), shown if is_added else None
