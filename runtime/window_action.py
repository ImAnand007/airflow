from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .result import DONE, FAILED, STOPPED
from .windows import TOLERANCE_POINTS, Placement, place

Frame = tuple[float, float, float, float]
FRAME_LENGTH = 4
UNREADABLE = "the window or its screen could not be read"


class WindowController(Protocol):
    def front_window(self) -> object | None: ...

    def frame(self, window: object) -> Frame | None: ...

    def visible_frame(self, window: object) -> Frame | None: ...

    def move(self, window: object, placement: Placement, original: Frame) -> bool: ...


@dataclass(frozen=True)
class WindowOutcome:
    status: str
    detail: str = ""


def move_window(windows: WindowController, direction: str,
                should_stop: Callable[[], bool]) -> WindowOutcome:
    """Place the front window on one side of its screen, over it, or centred.

    Args:
        windows: The window controller for the target platform.
        direction: left, right, full or center.
        should_stop: Checked once before the move, after the placement is worked out.

    Returns:
        The status and any reason shown to the user.
    """
    window = windows.front_window()
    if window is None:
        return WindowOutcome(FAILED, "there is no window in front to put anywhere")

    original = _parse_frame(windows.frame(window))
    visible = _parse_frame(windows.visible_frame(window))
    if original is None or visible is None:
        return WindowOutcome(FAILED, UNREADABLE)

    wanted = place(direction, visible, (original[2], original[3]))
    target = _parse_frame(wanted.as_frame())
    if target is None:
        return WindowOutcome(FAILED, UNREADABLE)

    if should_stop():
        return WindowOutcome(STOPPED)

    if not windows.move(window, wanted, original):
        return WindowOutcome(FAILED, "the window did not accept the move or the size")

    if _arrived(windows.frame(window), target):
        return WindowOutcome(DONE)

    _restore(windows, window, original)
    return _clamped_outcome(windows.frame(window), original)


def _restore(windows: WindowController, window: object, original: Frame) -> None:
    """Put the window back where it was before a move the system clamped to another size."""
    placement = Placement(*original[:4])
    windows.move(window, placement, original)


def _parse_frame(frame: object) -> Frame | None:
    """Return a frame with four finite coordinates and positive size, otherwise None."""
    if not isinstance(frame, (tuple, list)) or len(frame) != FRAME_LENGTH:
        return None

    if not all(_is_finite_number(value) for value in frame):
        return None

    validated = (float(frame[0]), float(frame[1]), float(frame[2]), float(frame[3]))
    if validated[2] <= 0.0 or validated[3] <= 0.0:
        return None

    return validated


def _is_finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _arrived(now: object, wanted: object) -> bool:
    """Whether the window is where it was asked to be, within TOLERANCE_POINTS."""
    current_frame = _parse_frame(now)
    target_frame = _parse_frame(wanted)
    if current_frame is None or target_frame is None:
        return False

    return all(abs(got - asked) <= TOLERANCE_POINTS
               for got, asked in zip(current_frame, target_frame))


def _clamped_outcome(left: object, original: Frame) -> WindowOutcome:
    if _arrived(left, original):
        return WindowOutcome(FAILED, "the system clamped the window: it is put back where it was")
    return WindowOutcome(FAILED, f"the system clamped the window: it is left at {_frame_text(left)}")


def _frame_text(frame: object) -> str:
    """The frame as it is told to the user, in points: "x, y, width, height"."""
    validated = _parse_frame(frame)
    if validated is None:
        return "an unknown place"
    return ", ".join(f"{value:.0f}" for value in validated)
