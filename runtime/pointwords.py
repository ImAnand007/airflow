from __future__ import annotations

import threading
from dataclasses import dataclass

from . import ground, vision
from .host import crop, ocrbridge
from .rereading import RereadWords

# How far around a point the words under it are read, before a click on it is judged. A region of
# 240 x 84 points is the widest crop that keeps the recogniser fast: from 244 points wide it costs
# about 24 ms, against about 15 ms here (measured on an M3 Pro with benchmark/pointwords.py over 26
# words at 13, 15 and 17 points, two fonts, two backgrounds). The level stays accurate: fast reads a
# C as a G in some fonts (Continuar -> Gontinuar, Close -> Glose at 15 points), which would hide a
# dangerous word from the rules, for about 9 ms less.
WORDS_REACH_IN_POINTS = (120.0, 42.0)
WORDS_NEAR_IN_POINTS = 14.0
WORDS_RECOGNITION_LEVEL = "accurate"

NAMING_ATTRIBUTES = ("AXTitle", "AXDescription", "AXHelp")
# The reader labels a text element by the value it holds, so that value names it too.
VALUE_ATTRIBUTE = "AXValue"
VALUE_NAMED_ROLES = ("AXStaticText",)

# One click reads its point again right before it lands: a fresh capture with the same pixels says the same.
_read_again = RereadWords(vision.read_text, ocrbridge.default_graphics())
_warming = False


@dataclass(frozen=True)
class Under:
    """What a click on a point would press, as far as this Mac can tell before it is made."""
    readable: bool = True      # the screen could be looked at
    inside: bool = True        # the point is inside the window that is worked in
    words: str = ""            # every text at the point, or the name accessibility gives what is there
    name: str = ""             # the name accessibility gives what is at the point: a name anchor


def under(reader, pid: int | None, x: float, y: float, grab=vision.grab, read=_read_again,
          allowed=vision.available, name=None) -> Under:
    """Read what is at a point: first the words on the screen there, and when there are none (an
    icon) the name the accessibility tree has for what is under it. Never raises: what cannot be
    read is reported to the executor as unreadable."""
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

        return Under(words=words or anchor, name=anchor)
    except Exception:  # noqa: BLE001 - a screen that cannot be read is told apart from one with nothing on it
        return Under(readable=False)


def name_at(reader, pid: int, x: float, y: float) -> str:
    """The name accessibility gives what is at this point of the screen, "" when it cannot say."""
    try:
        element = element_at(reader, pid, x, y)
        if element is None:
            return ""
        raw = reader.ax.attrs(element, ["AXRole", *NAMING_ATTRIBUTES, VALUE_ATTRIBUTE]) or {}
    except Exception:  # noqa: BLE001
        return ""
    return name_from(raw)


def name_from(attributes: dict) -> str:
    """The name accessibility gives an element through its attributes, "" when it has none."""
    names = [str(attributes.get(key) or "").strip() for key in NAMING_ATTRIBUTES]
    if attributes.get("AXRole") in VALUE_NAMED_ROLES:
        names.append(str(attributes.get(VALUE_ATTRIBUTE) or "").strip())

    return " | ".join(text for text in names if text)


def element_at(reader, pid: int, x: float, y: float) -> object | None:
    """Read the live accessibility handle under a global point."""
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
