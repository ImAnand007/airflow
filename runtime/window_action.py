from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from .result import DONE, FAILED, STOPPED
from .windows import TOLERANCE_POINTS, Placement, place

Frame = tuple[float, float, float, float]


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

    original = windows.frame(window)
    visible = windows.visible_frame(window)
    if original is None or visible is None:
        return WindowOutcome(FAILED, "the window or its screen could not be read")

    wanted = place(direction, visible, (original[2], original[3]))
    if should_stop():
        return WindowOutcome(STOPPED)

    if not windows.move(window, wanted, original):
        return WindowOutcome(FAILED, "the window did not accept the move or the size")

    if _arrived(windows.frame(window), wanted.as_frame()):
        return WindowOutcome(DONE)

    _restore(windows, window, original)
    return _clamped_outcome(windows.frame(window), original)


def _restore(windows: WindowController, window: object, original: Frame) -> None:
    """Put the window back where it was before a move the system clamped to another size."""
    placement = Placement(*original[:4])
    windows.move(window, placement, original)


def _arrived(now: Sequence[float] | None, wanted: Sequence[float]) -> bool:
    """Whether the window is where it was asked to be, within TOLERANCE_POINTS."""
    if now is None:
        return False
    return all(abs(got - asked) <= TOLERANCE_POINTS for got, asked in zip(now, wanted))


def _clamped_outcome(left: Frame | None, original: Frame) -> WindowOutcome:
    if _arrived(left, original):
        return WindowOutcome(FAILED, "the system clamped the window: it is put back where it was")
    return WindowOutcome(FAILED, f"the system clamped the window: it is left at {_frame_text(left)}")


def _frame_text(frame: Sequence[float] | None) -> str:
    """The frame as it is told to the user, in points: "x, y, width, height"."""
    if frame is None:
        return "an unknown place"
    return ", ".join(f"{value:.0f}" for value in frame)
