from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from . import target as command_target

FRONT_BACK_TIMEOUT_IN_SECONDS = 1.0
FRONT_POLL_INTERVAL_IN_SECONDS = 0.05
BROWSER_ACTIVATION_POLLS = 10
# Closer than this, the pointer is where the user left it and is not moved.
POINTER_AT_REST_IN_POINTS = 1.0


class Pointer(Protocol):
    def pointer_position(self) -> tuple[float, float]:
        """Where the pointer is now, in global points."""

    def pointer_idle_seconds(self) -> float:
        """Seconds since the user's hand last moved the pointer."""

    def move_pointer(self, x: float, y: float) -> None:
        """Put the pointer at a point at once."""


@dataclass(frozen=True)
class Handback:
    user_pid: int
    target_pid: int
    pointer: tuple[float, float]
    taken_at_in_seconds: float


def remember(reader, target_pid: int, pointer: Pointer, *,
             clock: Callable[[], float] = time.monotonic) -> Handback | None:
    """What the user had before the target is brought forward: the app in front and the pointer.

    Returns:
        None when the app in front is unknown or already the target: there is nothing to give back.
    """
    front = command_target.actual_front(reader)
    if not front or not front.get("pid") or int(front["pid"]) == target_pid:
        return None

    return Handback(user_pid=int(front["pid"]), target_pid=target_pid, pointer=pointer.pointer_position(),
                    taken_at_in_seconds=clock())


def browser_came_forward(reader, saved: Handback, should_stop: Callable[[], bool]) -> bool:
    """Allow delayed activation after navigation, yielding to any other app switch."""
    for attempt in range(BROWSER_ACTIVATION_POLLS + 1):
        if should_stop():
            return False

        process = _front_pid(reader)
        if process == saved.target_pid:
            return True
        if process != saved.user_pid:
            return False
        if attempt < BROWSER_ACTIVATION_POLLS:
            reader.pump(FRONT_POLL_INTERVAL_IN_SECONDS)

    return False


def target_in_front(reader, pid: int) -> bool:
    """Whether the app at `pid` holds the front now, an unknown front counting as not."""
    return bool(pid) and _front_pid(reader) == pid


def hand_moved_since(handback: Handback, pointer: Pointer, *,
                     clock: Callable[[], float] = time.monotonic) -> bool:
    """Whether the user's hand moved the pointer since the handback was remembered."""
    return pointer.pointer_idle_seconds() < clock() - handback.taken_at_in_seconds


def give_back(reader, handback: Handback, pointer: Pointer, *,
              clock: Callable[[], float] = time.monotonic,
              should_stop: Callable[[], bool] | None = None,
              is_input_uncertain: Callable[[], bool] | None = None,
              can_restore: Callable[[], bool] | None = None) -> None:
    """Give the front back to the user's app and put the pointer where the user left it.

    Nothing is touched when the user went to a third app meanwhile, when the user's hand moved
    the pointer since, or when a guard asks to abandon the handback.
    """
    if _should_abandon(should_stop, is_input_uncertain):
        return

    front = command_target.actual_front(reader)
    front_pid = int((front or {}).get("pid") or 0)
    if front_pid not in (handback.target_pid, handback.user_pid):
        return

    if hand_moved_since(handback, pointer, clock=clock):
        return

    if front_pid == handback.target_pid and not _bring_back(
            reader, handback.user_pid, clock, should_stop, is_input_uncertain, can_restore):
        return

    if _should_abandon(should_stop, is_input_uncertain):
        return
    x, y = handback.pointer
    now_x, now_y = pointer.pointer_position()
    if abs(now_x - x) + abs(now_y - y) < POINTER_AT_REST_IN_POINTS:
        return
    if not _is_in_front(reader, handback.user_pid) or hand_moved_since(handback, pointer, clock=clock):
        return
    if not _should_abandon(should_stop, is_input_uncertain):
        pointer.move_pointer(x, y)


def _front_pid(reader) -> int:
    front = command_target.actual_front(reader)
    return int((front or {}).get("pid") or 0)


def _bring_back(reader, pid: int, clock: Callable[[], float],
                should_stop: Callable[[], bool] | None,
                is_input_uncertain: Callable[[], bool] | None,
                can_restore: Callable[[], bool] | None) -> bool:
    """Wait for the original app to regain focus before restoring the pointer."""
    if _should_abandon(should_stop, is_input_uncertain):
        return False

    ax = reader.ax
    try:
        application = ax.app_element(pid)
        if can_restore is not None and not can_restore():
            return False
        if _should_abandon(should_stop, is_input_uncertain):
            return False
        ax.set_attr(application, "AXFrontmost", True)
    except (RuntimeError, OSError):
        return False

    deadline = clock() + FRONT_BACK_TIMEOUT_IN_SECONDS
    while clock() < deadline and not _is_in_front(reader, pid):
        if _should_abandon(should_stop, is_input_uncertain):
            return False
        reader.pump(FRONT_POLL_INTERVAL_IN_SECONDS)

    return not _should_abandon(should_stop, is_input_uncertain) and _is_in_front(reader, pid)


def _should_abandon(should_stop: Callable[[], bool] | None,
                    is_input_uncertain: Callable[[], bool] | None) -> bool:
    if should_stop is not None and should_stop():
        return True
    return is_input_uncertain is not None and is_input_uncertain()


def _is_in_front(reader, pid: int) -> bool:
    front = command_target.actual_front(reader)
    return bool(front) and int(front.get("pid") or 0) == pid
