from __future__ import annotations

import inspect
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from .longtask import signature
from .progress.stagnation import calm
from .result import DONE, Result
from .session_policy import window_signature
from .snapshot import Snapshot

DEFAULT_POLL_IN_SECONDS = 0.01
DEFAULT_QUIET_IN_SECONDS = 0.03
DEFAULT_WATCH_QUIET_IN_SECONDS = 0.08
DEFAULT_FIRST_IN_SECONDS = 0.3
WATCH_TIMEOUT_IN_SECONDS = 1.5


class Watch(Protocol):
    alive: bool

    def settle(self, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
               sleep: Callable[[float], None]) -> str: ...


def _accepts_stop(watch: Watch) -> bool:
    try:
        parameters = inspect.signature(watch.settle).parameters.values()
    except (AttributeError, TypeError, ValueError):
        return False

    return any(parameter.name == "stopped" or parameter.kind is inspect.Parameter.VAR_KEYWORD
               for parameter in parameters)


@dataclass(frozen=True)
class Waits:
    poll_s: float
    quiet_s: float
    watch_quiet_s: float
    first_s: float
    maximum_s: float
    unchanged_s: float | None = None     # the most a screen that shows no change is given, when that is less


@dataclass(frozen=True)
class Settled:
    seconds: float
    last: Snapshot | None = None
    is_still: bool = False               # whether the last read shows a change that had already stopped


def waits_for(values: Mapping[str, object], maximum_s: float) -> Waits:
    """The settle timings of data/fast.yaml: waits, bounded by the caller's own maximum."""
    return Waits(poll_s=_seconds(values, "poll_s", DEFAULT_POLL_IN_SECONDS),
                 quiet_s=_seconds(values, "settle_quiet_s", DEFAULT_QUIET_IN_SECONDS),
                 watch_quiet_s=_seconds(values, "quiet_s", DEFAULT_WATCH_QUIET_IN_SECONDS),
                 first_s=_seconds(values, "first_s", DEFAULT_FIRST_IN_SECONDS),
                 maximum_s=max(0.0, maximum_s))


def verified_success(result: Result) -> bool:
    """Whether an action succeeded and its effect was positively verified."""
    return result.status == DONE and result.verified


def shows_effect(before: Snapshot, now: Snapshot) -> bool:
    """Whether a later read differs by more than its title, a clock or where the focus is.

    A read that was cut short proves nothing: what it lacks is not what an action did. A menu that opened
    is told first, because under it the window is not read.
    """
    if now.context_menu and not before.context_menu:
        return True
    if any((read.stats.get("window") or {}).get("truncated") for read in (before, now)):
        return False

    return _content(before) != _content(now)


def _content(snapshot: Snapshot) -> int:
    calmed = calm(snapshot)

    return signature(replace(calmed, window="", elements=[replace(element, focused=False)
                                                          for element in calmed.elements]))


def settle_until_stable(read: Callable[[], Snapshot], before: int, waits: Waits, *,
                        clock: Callable[[], float], pump: Callable[[float], None],
                        stopped: Callable[[], bool]) -> tuple[float, Snapshot | None]:
    """Read until the screen settled, as `read_until_still` does, and say how long it took and the last read."""
    settled = read_until_still(read, before, waits, clock=clock, pump=pump, stopped=stopped)

    return settled.seconds, settled.last


def read_until_still(read: Callable[[], Snapshot], before: int, waits: Waits, *,
                     clock: Callable[[], float], pump: Callable[[float], None],
                     stopped: Callable[[], bool]) -> Settled:
    """Read until the screen moved away from `before` and then held still, or time ran out.

    A title or a clock that ticks does not keep it from being still.

    Args:
        read: The cheap read of the window, taken again and again.
        before: The signature of the screen taken before the action.
        waits: The poll interval, the quiet interval and the maximum wait.
        clock: The clock the wait is measured against, injected so its cost counts.
        pump: The wait between two reads, injected so a test never sleeps.
        stopped: Whether the user has stopped the command.

    Returns:
        The seconds waited, the last read, or None when nothing was read, and whether it had settled by then.
    """
    start = clock()
    deadline = start + waits.maximum_s
    unchanged_deadline = deadline if waits.unchanged_s is None else min(deadline, start + waits.unchanged_s)
    last: Snapshot | None = None
    changed_at: float | None = None
    seen: int | None = None
    while not stopped():
        read_at = clock()
        last = read()
        current = None if changed_at is None and signature(last) == before else _content(last)
        now = clock()
        if stopped():
            return Settled(max(0.0, now - start), last)
        if current != seen:
            changed_at, seen = now, current
        elif changed_at is not None and now >= changed_at + waits.quiet_s:
            return Settled(max(0.0, now - start), last, is_still=True)
        latest = unchanged_deadline if changed_at is None else deadline
        if now >= latest:
            return Settled(max(0.0, now - start), last)
        poll = waits.poll_s if waits.poll_s > 0 else DEFAULT_POLL_IN_SECONDS
        due = read_at + poll if changed_at is None else max(read_at + poll, changed_at + waits.quiet_s)
        _wait_until(min(due, latest), poll, pump, stopped, clock)

    return Settled(max(0.0, clock() - start), last)


def _wait_until(deadline: float, interval: float, pump: Callable[[float], None],
                stopped: Callable[[], bool], clock: Callable[[], float]) -> None:
    """Service stop checks between samples without walking the tree again."""
    remaining = deadline - clock()
    while remaining > 0 and not stopped():
        step = min(interval, remaining)
        pump(step)
        remaining = min(remaining - step, deadline - clock())


class _StopListening(Exception):
    pass


def _never_stopped() -> bool:
    return False


def _watch_wait(watch: Watch, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
                pump: Callable[[float], None], stopped: Callable[[], bool],
                clock: Callable[[], float]) -> tuple[str, float]:
    if stopped():
        return "", 0.0

    started = clock()

    def sleep(seconds: float) -> None:
        if stopped():
            raise _StopListening
        if seconds > 0:
            pump(seconds)
        if stopped():
            raise _StopListening

    try:
        if _accepts_stop(watch):
            said = watch.settle(mark, first_s=first_s, quiet_s=quiet_s, timeout_s=timeout_s,
                                sleep=sleep, stopped=stopped)
        else:
            said = watch.settle(mark, first_s=first_s, quiet_s=quiet_s, timeout_s=timeout_s, sleep=sleep)
    except _StopListening:
        return "", max(0.0, clock() - started)
    except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
        return "", max(0.0, clock() - started)

    return ("" if stopped() else str(said)), max(0.0, clock() - started)


def wait_for_quiet(heard: tuple[Watch, int], waits: Waits, pump: Callable[[float], None],
                   stopped: Callable[[], bool] | None = None,
                   clock: Callable[[], float] = time.monotonic) -> tuple[str, float]:
    """Let the app report its change and then go quiet, and say how long that took."""
    watch, mark = heard

    return _watch_wait(watch, mark, first_s=min(waits.first_s, waits.maximum_s),
                       quiet_s=waits.watch_quiet_s, timeout_s=waits.maximum_s,
                       pump=pump, stopped=stopped or _never_stopped, clock=clock)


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
        started = self.clock()
        fresh = self._next_snapshot(before, heard, read_back)

        return fresh, max(0.0, self.clock() - started)

    def _next_snapshot(self, before: Snapshot, heard: tuple[Watch, int] | None,
                       read_back: bool) -> Snapshot:
        if self.stopped():
            return before
        if read_back:
            return self.read_window()
        if heard is None:
            _, last = settle_until_stable(self.read_window, signature(before), self.waits,
                                          clock=self.clock, pump=self.pump, stopped=self.stopped)
            return last or before

        return self._with_watch(before, heard)

    def _with_watch(self, before: Snapshot, heard: tuple[Watch, int]) -> Snapshot:
        said, _ = _watch_wait(heard[0], heard[1], first_s=self.waits.first_s,
                              quiet_s=self.waits.watch_quiet_s, timeout_s=WATCH_TIMEOUT_IN_SECONDS,
                              pump=self.pump, stopped=self.stopped, clock=self.clock)
        if self.stopped():
            return before
        if said == "quiet":
            return self.read_window()
        if said != "silent":
            self.pump(self.chain_settle_s)
        if self.stopped():
            return before
        fresh = self.read_window()
        if said != "silent" and window_signature(fresh) == window_signature(before):
            self.pump(self.chain_confirm_s)
            if self.stopped():
                return fresh
            fresh = self.read_window()
        if self.stopped() or window_signature(fresh) == window_signature(before):
            return fresh

        return self._until_two_reads_agree(fresh)

    def _until_two_reads_agree(self, fresh: Snapshot) -> Snapshot:
        from . import ready
        first = [fresh]

        def sample() -> Snapshot:
            if self.stopped():
                raise _StopListening

            return first.pop() if first else self.read_window()

        def sleep(seconds: float) -> None:
            if self.stopped():
                raise _StopListening
            self.pump(seconds)
            if self.stopped():
                raise _StopListening

        try:
            waited = ready.wait_stable(sample, timeout_s=WATCH_TIMEOUT_IN_SECONDS,
                                       interval_s=self.chain_poll_s, clock=self.clock, sleep=sleep)
        except _StopListening:
            return fresh

        return waited.get("last") or fresh


def _seconds(values: Mapping[str, object], name: str, default: float) -> float:
    try:
        return float(values.get(name, default))
    except (TypeError, ValueError):
        return default
