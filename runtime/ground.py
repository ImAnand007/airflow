from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TypeGuard

import yaml

from .snapshot import Snapshot

# A place on the screen is acted on only when it can be trusted: two finite coordinates, inside the
# window it was read from and inside the element it was named on, and a name anchor the point can be
# judged by. What falls short abstains with a reason the person reads in their language
# (data/grounding.yaml): a wrong click is worse than a question.
WORDS_PATH = Path(__file__).resolve().parents[1] / "data" / "grounding.yaml"
Frame = list[float] | tuple[float, float, float, float]
Point = tuple[float, float]
# The kinds of node that are never a name anchor: a surface has no name of its own to judge a point
# by, and a menu is not under a point of the window that is worked in.
NOT_AN_ANCHOR = ("canvas", "menu")


@dataclass(frozen=True)
class Grounded:
    is_grounded: bool
    reason: str = ""
    point: tuple[float, float] | None = None
    square: str = ""


def is_finite(value: object) -> bool:
    """Whether a value read from the screen is a finite number."""
    if isinstance(value, int):
        return not isinstance(value, bool) and abs(value) <= sys.float_info.max

    return isinstance(value, float) and math.isfinite(value)


def is_point(point: object) -> TypeGuard[Point | list[float]]:
    """Whether this is two finite coordinates."""
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        return False
    return all(is_finite(value) for value in point)


def is_frame(frame: object) -> TypeGuard[Frame]:
    """Whether this is [x, y, width, height] on the screen: four finite numbers with a size."""
    if not isinstance(frame, (list, tuple)) or len(frame) != 4:
        return False
    if not all(is_finite(value) for value in frame):
        return False
    right, bottom = frame[0] + frame[2], frame[1] + frame[3]

    return is_point((right, bottom)) and right > frame[0] and bottom > frame[1]


def inside(frame: Frame, point: Point | list[float]) -> bool:
    """Exclude the far edges shared with adjacent controls."""
    x, y, width, height = frame
    return x <= point[0] < x + width and y <= point[1] < y + height


def relative(frame: object, point: object) -> Grounded:
    """A point counted from a frame's top-left corner as a point on the screen, or why it cannot be."""
    if not is_frame(frame):
        return Grounded(False, "no_bounds")
    if not is_point(point):
        return Grounded(False, "not_a_number")
    on_screen = frame[0] + point[0], frame[1] + point[1]
    if not inside(frame, on_screen):
        return Grounded(False, "outside_the_element")
    return Grounded(True, point=on_screen)


def screen(frame: object, point: object) -> Grounded:
    """A point already on the screen, when it lies inside the window frame it was read from."""
    if not is_frame(frame):
        return Grounded(False, "no_bounds")
    if not is_point(point):
        return Grounded(False, "not_a_number")
    if not inside(frame, point):
        return Grounded(False, "outside_the_window")
    return Grounded(True, point=(float(point[0]), float(point[1])))


def anchors(snapshot: Snapshot | None, point: Point) -> tuple[str, ...]:
    """Find all equally specific visible accessibility names at a point."""
    if snapshot is None or not is_point(point):
        return ()

    at_point = [
        element for element in snapshot.elements
        if not element.seen and not element.offscreen and element.kind not in NOT_AN_ANCHOR
        and element.label and element.label.strip() and is_frame(element.frame) and inside(element.frame, point)
    ]
    if not at_point:
        return ()

    smallest = min(e.frame[2] * e.frame[3] for e in at_point)

    return tuple(e.label for e in at_point if e.frame[2] * e.frame[3] == smallest)


def anchor_label(snapshot: Snapshot | None, point: Point, ambiguous: str | None = "") -> str | None:
    """Return the unique control name or the caller's fallback for a tie.

    Controls that share a name at the same point are one name, not a tie: what is judged is the
    name, and the same name carries the same risk.
    """
    names = tuple(dict.fromkeys(anchors(snapshot, point)))
    if len(names) > 1:
        return ambiguous

    return names[0] if names else ""


def name_of(words: str, anchor: str) -> str:
    """What a point is judged by: the words read there and the name accessibility gives it.

    The name anchor is never dropped for a guess and the words are never hidden by it: both are
    judged when both are known, so a dangerous word at the point is still seen."""
    if not anchor or anchor in words.split(" | "):
        return words
    if not words:
        return anchor
    return f"{words} | {anchor}"


@lru_cache(maxsize=None)
def _messages() -> dict[str, dict[str, str]]:
    with open(WORDS_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def explain(reason: str, code: str = "en") -> str:
    """The sentence a person reads when a place is not trusted, in the language they are using."""
    messages = _messages()
    chosen = messages.get(code) or messages.get("en") or {}
    return str(chosen.get(reason) or reason)
