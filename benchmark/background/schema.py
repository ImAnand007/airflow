from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

Point = tuple[float, float]


@dataclass(frozen=True)
class AppSighting:
    pid: int
    bundle_id: str
    path: str = ""

    def describe(self) -> str:
        """The app as a report names it."""
        return f"{self.bundle_id or 'an app with no bundle id'} (pid {self.pid})"


@dataclass(frozen=True)
class WindowSighting:
    owner_pid: int
    number: int | None
    title: str

    def is_same_window(self, other: WindowSighting | None) -> bool:
        """Whether two sightings are one window: by its number when both have one, else by owner and title."""
        if other is None:
            return False
        if self.number is not None and other.number is not None:
            return self.number == other.number
        return self.owner_pid == other.owner_pid and self.title == other.title

    def describe(self) -> str:
        """The window as a report names it."""
        number = f" #{self.number}" if self.number is not None else ""
        return f"window{number} {self.title!r} of pid {self.owner_pid}"


@dataclass(frozen=True)
class Reading:
    front_app: AppSighting | None
    focused_window: WindowSighting | None
    key_window: WindowSighting | None
    pointer: Point | None


@dataclass(frozen=True)
class Sample:
    at_seconds: float
    reading: Reading


@dataclass(frozen=True)
class Activation:
    at_seconds: float
    app: AppSighting


@dataclass(frozen=True)
class UserSwitch:
    at_seconds: float
    to_pid: int


@dataclass(frozen=True)
class Watched:
    user_pid: int
    target_pid: int


@dataclass(frozen=True)
class Timeline:
    watched: Watched
    samples: tuple[Sample, ...]
    activations: tuple[Activation, ...] = ()
    switches: tuple[UserSwitch, ...] = ()
    has_activation_history: bool = False


@dataclass(frozen=True)
class FocusChange:
    at_seconds: float
    kind: str
    before: str
    after: str


@dataclass(frozen=True)
class PointerMove:
    at_seconds: float
    before: Point
    after: Point


@dataclass(frozen=True)
class AwayInterval:
    started_at_seconds: float
    ended_at_seconds: float
    pids: tuple[int, ...]
    returned: bool

    @property
    def seconds(self) -> float:
        """How long the user's app was not in front."""
        return round(self.ended_at_seconds - self.started_at_seconds, 3)

    def covers(self, at_seconds: float, margin_in_seconds: float) -> bool:
        """Whether a moment falls in the interval, widened by a margin on both sides."""
        return self.started_at_seconds - margin_in_seconds <= at_seconds <= self.ended_at_seconds + margin_in_seconds


@dataclass(frozen=True)
class ForwardInterval:
    away: AwayInterval
    pointer_back: bool


@dataclass(frozen=True)
class Verdict:
    samples_taken: int
    unreadable_samples: int
    has_activation_history: bool
    focus_changes: tuple[FocusChange, ...]
    pointer_moves: tuple[PointerMove, ...]
    away_intervals: tuple[AwayInterval, ...]
    forward_intervals: tuple[ForwardInterval, ...]

    @property
    def longest_away_in_seconds(self) -> float:
        """The longest time the front app was not the user's app."""
        return max((interval.seconds for interval in self.away_intervals), default=0.0)

    @property
    def total_away_in_seconds(self) -> float:
        """All the time another app held the front."""
        return round(sum(interval.seconds for interval in self.away_intervals), 3)

    @property
    def clean(self) -> bool:
        """Whether the user's focus and pointer never changed without them."""
        return not (self.focus_changes or self.pointer_moves or self.away_intervals)


class Probe(Protocol):
    def read(self) -> Reading:
        """What has the focus and where the pointer is, now."""

    def listen_for_activations(self, on_activation: Callable[[AppSighting], None]) -> bool:
        """Report every app activation; False when the system offers no such history."""

    def stop_listening(self) -> None:
        """Stop reporting activations."""


class WatchingWitness(Protocol):
    def start(self) -> None:
        """Start watching."""

    def stop(self) -> Verdict:
        """Stop watching and judge what was seen."""


class BackgroundAgent(Protocol):
    def begin(self) -> None:
        """Start a command with its target in front, as the key going down does."""

    def __call__(self, request: str, lang: str) -> dict:
        """Finish the command: {answer, steps, seconds, cloud_calls, cost_usd, stopped_because, error}."""


class BackgroundHost(Protocol):
    def run_line(self, line: str) -> None:
        """Run one starting line."""

    def state(self) -> dict:
        """The state of the app in front, with the scratch folder."""

    def stop(self) -> None:
        """Ask the running command to stop."""

    def tidy(self) -> None:
        """Leave the Mac as it was before the task."""

    def browsers(self) -> set[str]:
        """The bundle ids of the known browsers."""

    def front_app(self) -> AppSighting | None:
        """The app the system has in front now."""

    def show_user_app(self) -> AppSighting | None:
        """Bring the benchmark's own user app to the front, or None when it cannot."""

    def watch(self, watched: Watched) -> WatchingWitness:
        """A witness for one task."""

    def state_of(self, target: AppSighting) -> dict:
        """The state of the target's window, read while another app is in front."""

    def close_target_window(self, target: AppSighting) -> bool:
        """Close the target's window as the user would."""

    def text_typed_in_user_app(self) -> str:
        """What the user's window holds."""

    def wait_for_late_effects(self) -> None:
        """Keep the witness watching a moment after the agent returned."""
