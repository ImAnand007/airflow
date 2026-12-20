from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class Stoppable(Protocol):
    def is_set(self) -> bool: ...


class ClearableStop(Stoppable, Protocol):
    def clear(self) -> None: ...


@dataclass(frozen=True)
class StopMark:
    revision: int | None
    is_set: bool


def _revision(stop: object) -> int | None:
    revision = getattr(stop, "revision", None)
    if callable(revision):
        return int(revision())
    return None


def capture_stop(stop: Stoppable) -> StopMark:
    """Snapshot the stop state when an utterance or chunk begins."""
    return StopMark(_revision(stop), bool(stop.is_set()))


def authorize_stop(stop: ClearableStop, mark: StopMark) -> bool:
    """Clear a stop older than `mark`, and veto when a newer stop arrived since."""
    clear_if_current = getattr(stop, "clear_if_current", None)
    if mark.revision is not None and callable(clear_if_current):
        return bool(clear_if_current(mark.revision))

    if stop.is_set() and not mark.is_set:
        return False

    stop.clear()
    return True


def may_replay(stop: Stoppable, mark: StopMark | None, should_stop: Callable[[], bool] | None) -> bool:
    """Reject a late hearing after shutdown or any newer cancellation, even one since cleared."""
    if should_stop is not None and should_stop():
        return False

    current = capture_stop(stop)
    return not current.is_set and mark is not None and current.revision == mark.revision


class StopTracker:
    def __init__(self) -> None:
        self._revision: int | None = None
        self._was_set = False

    def observe(self, stop: Stoppable) -> bool:
        """Record the stop state and return whether a new stop, including a repeat, happened."""
        revision = _revision(stop)
        if revision is not None:
            has_just_stopped = self._revision is not None and revision != self._revision
            self._revision = revision
            return has_just_stopped

        is_set = stop.is_set()
        has_just_stopped = is_set and not self._was_set
        self._was_set = is_set
        return has_just_stopped
