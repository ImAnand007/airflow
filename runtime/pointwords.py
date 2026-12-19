from __future__ import annotations

import threading
from dataclasses import dataclass, field

from . import ground, groundboard, surfacewords, vision
from .host import crop

# How far around a point the words under it are read, before a click on it is judged. A region of
# 240 x 84 points is the widest crop that keeps the recogniser fast: from 244 points wide it costs
# about 24 ms, against about 15 ms here (measured on an M3 Pro with benchmark/pointwords.py over 26
# words at 13, 15 and 17 points, two fonts, two backgrounds). The level stays accurate: fast reads a
# C as a G in some fonts (Continuar -> Gontinuar, Close -> Glose at 15 points), which would hide a
# dangerous word from the rules, for about 9 ms less.
WORDS_REACH_IN_POINTS = (120.0, 42.0)
WORDS_NEAR_IN_POINTS = 14.0
WORDS_RECOGNITION_LEVEL = "accurate"


_warming = False


@dataclass(frozen=True)
class Under:
    """What a click on a point would press, as far as this Mac can tell before it is made."""
    readable: bool = True      # the screen could be looked at
    inside: bool = True        # the point is inside the window that is worked in
    words: str = ""            # every text at the point, or the name accessibility gives what is there
    name: str = ""             # the name accessibility gives what is at the point: a name anchor
    labels: groundboard.Labels = field(default_factory=list)


def under(reader, pid: int | None, x: float, y: float, grab=vision.grab, read=vision.read_text,
          allowed=vision.available, name=None, surface_frame: list[float] | None = None) -> Under:
    """Read what is at a point: first the words on the screen there, and when there are none (an
    icon) the name the accessibility tree has for what is under it. Never raises: what cannot be
    read is reported as such, so that the caller asks instead of clicking blind."""
    try:
        if not pid or not allowed():
            return Under(readable=False)
        image, frame = grab(pid)
        if image is None or not frame:
            return Under(readable=False)
        if not ground.screen(frame, (x, y)).is_grounded:
            return Under(inside=False)
        words = words_at(pid, x, y, read=read, window=(image, frame))
        anchor = (name or name_at)(reader, pid, x, y)
        labels = []
        if surface_frame is not None and groundboard.is_board_frame(surface_frame):
            labels = surfacewords.drawn(pid, surface_frame, grab=lambda _: (image, frame), read=read, allowed=allowed)

        return Under(words=words or anchor, name=anchor, labels=labels)
    except Exception:  # noqa: BLE001 - a screen that cannot be read is told apart from one with nothing on it
        return Under(readable=False)


def name_at(reader, pid: int, x: float, y: float) -> str:
    """The name accessibility gives what is at this point of the screen, "" when it cannot say."""
    try:
        element = _element_at(reader, pid, x, y)
        if element is None:
            return ""
        raw = reader.ax.attrs(element, ["AXRole", "AXTitle", "AXDescription", "AXHelp"]) or {}
    except Exception:  # noqa: BLE001
        return ""
    return " | ".join(text for text in (str(raw.get(key) or "").strip() for key in ("AXTitle", "AXDescription", "AXHelp")) if text)


def _element_at(reader, pid: int, x: float, y: float) -> object | None:
    hit_test = getattr(reader.ax, "element_at", None)
    if not callable(hit_test):
        hit_test = getattr(reader, "element_at", None)
    if callable(hit_test):
        return hit_test(pid, x, y)

    err, element = reader.ax.AS.AXUIElementCopyElementAtPosition(
        reader.ax.app_element(pid), float(x), float(y), None)
    return element if err == 0 else None


def warm(read=vision.read_text) -> None:
    """Have the text recogniser loaded before the first click on a point needs it: its first read in
    a process took 238 ms and the ones after it 16 to 22 ms (measured 17 Dec 2026). Done once, on a
    thread of its own, on a blank picture."""
    global _warming
    if _warming:
        return
    _warming = True

    def load() -> None:
        try:
            blank = crop.blank_image(64, 32)
            if blank is not None:
                read(blank, vision.settings()["languages"], level=WORDS_RECOGNITION_LEVEL)
        except Exception:  # noqa: BLE001 - warming is best effort: the first real read loads it otherwise
            pass

    threading.Thread(target=load, name="words-warm", daemon=True).start()


def words_at(pid: int, x: float, y: float, grab=vision.grab, read=vision.read_text, window=None) -> str:
    """The words on the screen at a point, read on this Mac: what a click there would press.
    A click on a point has no control's name to be judged by, so the rules judge these words.
    `window` is an already-taken (image, frame) for this pid, passed by a caller that has one."""
    image, frame = window if window is not None else grab(pid)
    if image is None or not frame:
        return ""
    reach_x, reach_y = WORDS_REACH_IN_POINTS
    left, top = max(frame[0], x - reach_x), max(frame[1], y - reach_y)
    width, height = min(frame[0] + frame[2], x + reach_x) - left, min(frame[1] + frame[3], y + reach_y) - top
    if width <= 0 or height <= 0:
        return ""
    cropped = crop.crop_in_points(image, frame, [left, top, width, height])
    if cropped is None:
        return ""
    cropped_x, cropped_y, cropped_width, cropped_height = cropped.frame
    found = []
    for text, (bx, by, bw, bh) in read(cropped.image, vision.settings()["languages"], level=WORDS_RECOGNITION_LEVEL):
        box = (cropped_x + bx * cropped_width, cropped_y + by * cropped_height,
               bw * cropped_width, bh * cropped_height)
        if not ground.is_frame(box):
            continue
        if (box[0] - WORDS_NEAR_IN_POINTS <= x <= box[0] + box[2] + WORDS_NEAR_IN_POINTS
                and box[1] - WORDS_NEAR_IN_POINTS <= y <= box[1] + box[3] + WORDS_NEAR_IN_POINTS):
            found.append(text)
    # All of them: a short dangerous word beside a longer harmless line must still be judged.
    return " | ".join(dict.fromkeys(found))
