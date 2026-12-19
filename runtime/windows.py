from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

TOLERANCE_POINTS = 2.0


@dataclass(frozen=True)
class Placement:
    """A window's new frame, in accessibility's coordinates (origin top left, Y down).

    keeps_size: the window's size is kept, so only its position is written (center). Every other
    placement resizes it.
    """

    x: float
    y: float
    width: float
    height: float
    keeps_size: bool = False

    def as_frame(self) -> list[float]:
        return [self.x, self.y, self.width, self.height]


def place(direction: str, visible: tuple[float, float, float, float],
          size: tuple[float, float]) -> Placement:
    """Where the window goes for one of the four words of the `window` action line.

    Args:
        direction: left, right, full or center.
        visible: The visible part of the window's screen, (x, y, width, height).
        size: The window's own (width, height), kept by center.

    Returns:
        Its new frame. left and right are the halves of the visible frame; full is all of it
        (which is not macOS full screen); center keeps the size and sits it in the middle.
    """
    visible_x, visible_y, visible_width, visible_height = visible
    width, height = size
    if direction == "left":
        return Placement(visible_x, visible_y, visible_width / 2.0, visible_height)
    if direction == "right":
        return Placement(visible_x + visible_width / 2.0, visible_y, visible_width / 2.0, visible_height)
    if direction == "full":
        return Placement(visible_x, visible_y, visible_width, visible_height)
    if direction == "center":
        return Placement(visible_x + (visible_width - width) / 2.0,
                         visible_y + (visible_height - height) / 2.0, width, height, keeps_size=True)
    raise ValueError(f"not a window direction: {direction!r}")


class Windows(Protocol):
    """The window side of the Mac, so the executor can be given another one in a test."""

    def front_window(self) -> object | None: ...

    def frame(self, window) -> tuple[float, float, float, float] | None: ...

    def visible_frame(self, window) -> tuple[float, float, float, float] | None: ...

    def move(self, window, placement: Placement,
             original: tuple[float, float, float, float]) -> bool: ...