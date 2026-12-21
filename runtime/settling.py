from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from .longtask import signature
from .session_policy import window_signature
from .snapshot import Snapshot

DEFAULT_POLL_IN_SECONDS = 0.01
DEFAULT_QUIET_IN_SECONDS = 0.03
DEFAULT_WATCH_QUIET_IN_SECONDS = 0.08
DEFAULT_FIRST_IN_SECONDS = 0.3
WATCH_TIMEOUT_IN_SECONDS = 1.5
READ_BACK_MARK = "read back"
NOT_READ_BACK_MARK = "no change was read back"
READ_BACK_DETAILS = frozenset((
    "selected",
    "named in its window",
    "confirmed in its window",
    "cancelled in its window",
))


class Watch(Protocol):
    alive: bool

    def settle(self, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
               sleep: Callable[[float], None]) -> str: ...


@dataclass(frozen=True)
class Waits:
    poll_s: float
    quiet_s: float
    watch_quiet_s: float
    first_s: float
    maximum_s: float


def waits_for(values: Mapping[str, object], maximum_s: float) -> Waits:
    """The settle timings of data/fast.yaml: waits, bounded by the caller's own maximum."""
    return Waits(poll_s=_seconds(values, "poll_s", DEFAULT_POLL_IN_SECONDS),
                 quiet_s=_seconds(values, "settle_quiet_s", DEFAULT_QUIET_IN_SECONDS),
                 watch_quiet_s=_seconds(values, "quiet_s", DEFAULT_WATCH_QUIET_IN_SECONDS),
                 first_s=_seconds(values, "first_s", DEFAULT_FIRST_IN_SECONDS),
                 maximum_s=max(0.0, maximum_s))


def effect_was_read_back(detail: str) -> bool:
    """Whether the executor said it already saw the effect of the action it ran."""
    if NOT_READ_BACK_MARK in detail:
        return False

    return READ_BACK_MARK in detail or detail in READ_BACK_DETAILS


def settle_until_stable(read: Callable[[], Snapshot], before: int, waits: Waits, *,
                        clock: Callable[[], float], pump: Callable[[float], None],
                        stopped: Callable[[], bool]) -> tuple[float, Snapshot | None]:
    """Read until the screen moved away from `before` and then held still, or time ran out.

    Args:
        read: The cheap read of the window, taken again and again.
        before: The signature of the screen taken before the action.
        waits: The poll interval, the quiet interval and the maximum wait.
        clock: The clock the wait is measured against, injected so its cost counts.
        pump: The wait between two reads, injected so a test never sleeps.
        stopped: Whether the user has stopped the command.

    Returns:
        The seconds waited and the last read, or None when nothing was read.
    """
    start = clock()
    deadline = start + waits.maximum_s
    last: Snapshot | None = None
    changed_at: float | None = None
    seen = before
    while not stopped():
        read_at = clock()
        last = read()
        current = signature(last)
        now = clock()
        if current != seen:
            changed_at, seen = now, current
        elif changed_at is not None and now - changed_at >= waits.quiet_s:
            return max(0.0, now - start), last
        if now >= deadline:
            return max(0.0, now - start), last
        delay = min(max(0.0, read_at + waits.poll_s - now), deadline - now)
        if delay > 0:
            pump(delay)

    return max(0.0, clock() - start), last


def wait_for_quiet(heard: tuple[Watch, int], waits: Waits,
                   pump: Callable[[float], None]) -> tuple[str, float]:
    """Let the app report its change and then go quiet, and say how long that took."""
    watch, mark = heard
    spent = 0.0

    def sleep(seconds: float) -> None:
        nonlocal spent
        if seconds > 0:
            spent += seconds
            pump(seconds)

    try:
        said = watch.settle(mark, first_s=min(waits.first_s, waits.maximum_s), quiet_s=waits.watch_quiet_s,
                            timeout_s=waits.maximum_s, sleep=sleep)
    except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
        return "", spent

    return str(said), spent


@dataclass(frozen=True)
class Settle:
    waits: Waits
    read_window: Callable[[], Snapshot]
    pump: Callable[[float], None]
    stopped: Callable[[], bool]
    clock: Callable[[], float]
    chain_settle_s: float
    chain_confirm_s: float
    chain_poll_s: float

    def before_next(self, before: Snapshot, heard: tuple[Watch, int] | None,
                    read_back: bool) -> tuple[Snapshot, float]:
        """Wait for an action to show before the next line of the same reply runs."""
        if read_back:
            return self.read_window(), 0.0
        if heard is None:
            spent, last = settle_until_stable(self.read_window, signature(before), self.waits,
                                              clock=self.clock, pump=self.pump, stopped=self.stopped)
            return (last or before), spent
        return self._with_watch(before, heard)

    def _with_watch(self, before: Snapshot, heard: tuple[Watch, int]) -> tuple[Snapshot, float]:
        started = self.clock()
        said = self._watch_settle(heard, self._remaining(started))
        if said == "quiet":
            return self.read_window(), self._elapsed(started)

        if said != "silent":
            self._wait_within(started, self.chain_settle_s)
        fresh = self.read_window()
        if said != "silent" and window_signature(fresh) == window_signature(before):
            self._wait_within(started, self.chain_confirm_s)
            fresh = self.read_window()
        if window_signature(fresh) == window_signature(before):
            return fresh, self._elapsed(started)

        return self._until_two_reads_agree(fresh, started)

    def _watch_settle(self, heard: tuple[Watch, int], remaining_s: float) -> str:
        watch, mark = heard
        timeout_s = min(remaining_s, WATCH_TIMEOUT_IN_SECONDS)
        try:
            said = watch.settle(mark, first_s=min(self.waits.first_s, timeout_s),
                                quiet_s=self.waits.watch_quiet_s, timeout_s=timeout_s, sleep=self.pump)
        except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
            return ""

        return str(said)

    def _until_two_reads_agree(self, fresh: Snapshot, started: float) -> tuple[Snapshot, float]:
        remaining_s = self._remaining(started)
        if remaining_s <= 0:
            return fresh, self._elapsed(started)

        from . import ready
        first = [fresh]

        def sample() -> Snapshot:
            return first.pop() if first else self.read_window()

        waited = ready.wait_stable(sample, timeout_s=remaining_s, interval_s=self.chain_poll_s,
                                   clock=self.clock, sleep=self.pump)

        return waited.get("last") or fresh, self._elapsed(started)

    def _wait_within(self, started: float, seconds: float) -> None:
        delay = min(max(0.0, seconds), self._remaining(started))
        if delay > 0:
            self.pump(delay)

    def _remaining(self, started: float) -> float:
        return max(0.0, self.waits.maximum_s - self._elapsed(started))

    def _elapsed(self, started: float) -> float:
        return max(0.0, self.clock() - started)


def _seconds(values: Mapping[str, object], name: str, default: float) -> float:
    try:
        return float(values.get(name, default))
    except (TypeError, ValueError):
        return default
