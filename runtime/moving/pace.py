from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from .limits import (LEAD_IN_SECONDS, LONGEST_SERIES_IN_SECONDS, LONGEST_WAIT_IN_SECONDS, WAIT_STEP_IN_SECONDS)

NOT_HELD = "{line}   -> not waited: a wait of a reply takes up to {longest:g} s, and all of them up to {series:g} s"


class Pumper(Protocol):
    def pump(self, seconds: float) -> None: ...


@dataclass
class Pace:
    clock: Callable[[], float]
    reader: Pumper
    stopped: Callable[[], bool]
    since: float = field(default=0.0, init=False)     # when the line before ran, or the picture was taken
    _due: float | None = field(default=None, init=False)
    _held_in_seconds: float = field(default=0.0, init=False)

    def begin(self, seen_at: float) -> None:
        """Start a reply: a wait before its first line counts from the moment its picture was taken."""
        self.since, self._due, self._held_in_seconds = seen_at, None, 0.0

    def holds(self, seconds: float, history: list[str], line: str) -> bool:
        """Wait for most of what a timed line asks, counted from the line before it.

        Args:
            seconds: What the line asks.
            history: What the planner is told: the line, or why it was not waited for.
            line: The line as the planner wrote it.

        Returns:
            Whether the reply goes on; a wait that is too long ends it, as its next lines were timed on it.
        """
        self._held_in_seconds += seconds
        if seconds > LONGEST_WAIT_IN_SECONDS or self._held_in_seconds > LONGEST_SERIES_IN_SECONDS:
            history.append(NOT_HELD.format(line=line, longest=LONGEST_WAIT_IN_SECONDS, series=LONGEST_SERIES_IN_SECONDS))
            return False

        history.append(line)
        self._due = (self.since if self._due is None else self._due) + seconds
        self._wait_until(self._due - LEAD_IN_SECONDS)

        return True

    def arrive(self) -> bool:
        """Wait for what is left before the next line, which runs now; False when the command was stopped."""
        due, self._due = self._due, None
        if due is not None:
            self._wait_until(due)
        self.since = self.clock()

        return not self.stopped()

    def watch_for(self, sees: Callable[[], bool | None], seconds: float) -> bool:
        """Whether something is seen within these seconds, asked again and again until it is."""
        until, remaining = self.clock() + seconds, seconds
        while not (has_seen := bool(sees())) and remaining > 0 and not self.stopped():
            self.reader.pump(WAIT_STEP_IN_SECONDS)
            remaining = min(remaining - WAIT_STEP_IN_SECONDS, until - self.clock())

        return has_seen

    def _wait_until(self, moment: float) -> None:
        remaining = moment - self.clock()
        while remaining > 0 and not self.stopped():
            step = min(WAIT_STEP_IN_SECONDS, remaining)
            self.reader.pump(step)
            remaining = min(remaining - step, moment - self.clock())

