from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

LEFT = "By the clock on the screen, {seconds} s are left until {hour}."
PASSED = "By the clock on the screen, {hour} passed {seconds} s ago."
FAR_SECONDS = 600
MOST_DRIFT_SECONDS = 2.0
HALF_DAY_SECONDS = 43200

_HOUR = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b(?:\s?([ap])\.?\s?m\b\.?)?", re.IGNORECASE)
_CLOCK = re.compile(r"\d{1,2}:\d{2}:\d{2}(?:\s?[ap]\.?\s?m\.?)?(?:\s[A-Z]{2,4})?", re.IGNORECASE)


@dataclass(frozen=True)
class Reading:
    clock_seconds: int
    read_at_s: float


class Deadline:
    def __init__(self, clock: Callable[[], float]) -> None:
        """Count the seconds to the hour that a request names, by a clock that the screen shows."""
        self._clock = clock
        self._hour = ""
        self._first: dict[str, Reading] = {}
        self._ticking: Reading | None = None
        self._ticking_label: str | None = None

    def begin(self, said: str) -> None:
        """Take the only hour named in the request and in what the planner waits for."""
        hours = {match[0] for match in _HOUR.finditer(said)}
        self._hour = hours.pop() if len(hours) == 1 else ""

    def see(self, texts: list[str]) -> None:
        """Find a clock in one more read: an hour under the same words that went on as much as the time did."""
        if not self._hour:
            return

        for label, text in zip(["", *texts], texts, strict=False):
            if not _CLOCK.fullmatch(text):
                continue

            reading = Reading(_seconds_of(text), self._clock())
            first = self._first.setdefault(label, reading)
            if reading.clock_seconds != first.clock_seconds and _went_on_with_the_time(first, reading):
                self._ticking, self._ticking_label = reading, label
            elif label == self._ticking_label:
                self._ticking = None             # it was paused or set again, so it no longer tells how long is left

    def note(self) -> str:
        """The seconds to the hour or since it, for the planner, or an empty text when it is far or unknown."""
        if self._ticking is None:
            return ""

        now = self._ticking.clock_seconds + self._clock() - self._ticking.read_at_s
        left = round(_seconds_of(self._hour) - now)
        left = (left + HALF_DAY_SECONDS // 2) % HALF_DAY_SECONDS - HALF_DAY_SECONDS // 2
        if abs(left) > FAR_SECONDS:
            return ""

        return (LEFT if left >= 0 else PASSED).format(seconds=abs(left), hour=self._hour)


def _went_on_with_the_time(first: Reading, latest: Reading) -> bool:
    shown = (latest.clock_seconds - first.clock_seconds) % HALF_DAY_SECONDS

    return abs(shown - (latest.read_at_s - first.read_at_s)) <= MOST_DRIFT_SECONDS


def _seconds_of(hour: str) -> int:
    """The seconds since the last midnight or noon: many clocks do not say which half of the day it is."""
    hours, minutes, seconds, _ = _HOUR.search(hour).groups()

    return int(hours) % 12 * 3600 + int(minutes) * 60 + int(seconds or 0)
