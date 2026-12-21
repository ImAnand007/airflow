from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import NotRequired, Protocol, TypedDict

from ..handback import Handback, Pointer
from ..target import Target
from .enums import FocusRefusal
from .limits import IDLE_BORROW_LIMIT_IN_SECONDS, TOTAL_BORROW_LIMIT_IN_SECONDS


class FrontApplication(TypedDict):
    pid: int
    name: NotRequired[str]
    bundle_id: NotRequired[str]
    path: NotRequired[str]


class FocusReader(Protocol):
    ax: object

    def actual_front(self) -> FrontApplication | None:
        """The app the system has in front, or None when it cannot be read."""

    def pump(self, seconds: float) -> None:
        """Let the system process events for a short wait."""


class Scheduler(Protocol):
    def schedule(self, delay_in_seconds: float, callback: Callable[[], None]) -> object:
        """Run the callback after the delay and return a handle safe to cancel."""

    def cancel(self, handle: object) -> None:
        """Cancel a callback that has not run yet."""


@dataclass(frozen=True)
class FocusDependencies:
    reader: FocusReader
    pointer: Pointer
    clock: Callable[[], float]
    scheduler: Scheduler
    should_stop: Callable[[], bool]
    is_input_uncertain: Callable[[], bool]


@dataclass(frozen=True)
class FocusPolicy:
    total_limit_in_seconds: float = TOTAL_BORROW_LIMIT_IN_SECONDS
    idle_limit_in_seconds: float = IDLE_BORROW_LIMIT_IN_SECONDS
    expected_front_pid: int | None = None


@dataclass(frozen=True)
class FocusDecision:
    is_allowed: bool
    is_reused: bool = False
    refusal: FocusRefusal | None = None


@dataclass(frozen=True)
class ActiveBorrow:
    target: Target
    handback: Handback
    last_activity_in_seconds: float
