from __future__ import annotations

from collections.abc import Callable

from . import ground, lang as L
from .host.ocr_scale import scale_for_text
from .snapshot import Element

Scaler = Callable[[object, list[float]], object]
_BOX_TOLERANCE = 1e-9


def scale_window(image: object, frame: list[float], scaler: Scaler | None) -> object:
    """Scale a captured window image for local OCR when it is safe.

    Args:
        image: Window image captured through the local capture path.
        frame: Window frame in points, [x, y, width, height].
        scaler: Optional scaler injected by tests; production uses the local text scaler.

    Returns:
        The image to read locally, scaled when useful and unchanged otherwise.
    """
    if scaler is not None:
        return scaler(image, frame)

    return scale_for_text(image, frame)


def elements_from_text(found: list[tuple[str, list[float]]], frame: list[float], known: set[str], first_id: int,
                       limit: int) -> list[Element]:
    """Elements for what was read, placed on the screen. Text the accessibility tree already
    names is left out (it has a real element), and so is the same text at the same place."""
    if limit <= 0 or not ground.is_frame(frame):
        return []

    out: list[Element] = []
    taken: set = set()
    for text, raw in found:
        if not ground.is_frame(raw):
            continue
        x, y, w, h = (float(value) for value in raw)
        if (x < -_BOX_TOLERANCE or y < -_BOX_TOLERANCE
                or x + w > 1 + _BOX_TOLERANCE or y + h > 1 + _BOX_TOLERANCE):
            continue
        left, top = max(x, 0.0), max(y, 0.0)
        w, h = min(x + w, 1.0) - left, min(y + h, 1.0) - top
        x, y = left, top
        label = text.strip()[:80]
        key = (L.fold(label), round(x, 2), round(y, 2))
        if not label or L.fold(label) in known or key in taken or w <= 0 or h <= 0:
            continue
        taken.add(key)
        place = [round(frame[0] + x * frame[2], 1), round(frame[1] + y * frame[3], 1),
                 round(w * frame[2], 1), round(h * frame[3], 1)]
        out.append(Element(id=first_id + len(out), role="AXStaticText", kind="link", label=label,
                           frame=place, seen=True))
        if len(out) >= limit:
            break

    return out
