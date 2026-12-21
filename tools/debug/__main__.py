from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, TextIO

from .lease import (
    HEARTBEAT_INTERVAL_SECONDS,
    LeaseConflict,
    LeaseError,
    LeaseLost,
    LeaseUnsafe,
    MarkerLease,
)
from .reader import MAXIMUM_LAST_ROWS, LogFollower, RawRow, RowProjector, read_recent

DEFAULT_LOGS_DIRECTORY = "~/Library/Application Support/Freefall/core/logs"
DEFAULT_LAST_ROWS = 10
MAXIMUM_FOLLOW_SECONDS = 3600.0
FOLLOW_POLL_SECONDS = 0.2


class CliError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise CliError


@dataclass(frozen=True)
class Configuration:
    logs_directory: Path
    last: int
    follow: bool
    seconds: float | None
    live: bool


@dataclass(frozen=True)
class Runtime:
    stdout: TextIO
    stderr: TextIO
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    monotonic_clock: Callable[[], float] | None = None


@dataclass(frozen=True)
class _FollowPlan:
    follower: LogFollower
    lease: MarkerLease | None
    runtime: Runtime
    deadline: float | None


def default_runtime() -> Runtime:
    """Build the process streams and timing collaborators."""
    return Runtime(sys.stdout, sys.stderr, time.time, time.sleep, time.monotonic)


def _elapsed_clock(runtime: Runtime) -> Callable[[], float]:
    if runtime.monotonic_clock is not None:
        return runtime.monotonic_clock
    return runtime.clock


def _parse_last(value: str) -> int:
    try:
        count = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("invalid --last") from error
    if count < 0 or count > MAXIMUM_LAST_ROWS:
        raise argparse.ArgumentTypeError("--last is out of range")
    return count


def _parse_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("invalid --seconds") from error
    if not math.isfinite(seconds) or seconds <= 0 or seconds > MAXIMUM_FOLLOW_SECONDS:
        raise argparse.ArgumentTypeError("--seconds is out of range")
    return seconds


def parse_arguments(arguments: Sequence[str] | None = None) -> Configuration:
    """Parse and validate command line options."""
    parser = _Parser(prog="python -m tools.debug", add_help=True)
    parser.add_argument("--logs", default=DEFAULT_LOGS_DIRECTORY, help="Freefall logs directory")
    parser.add_argument("--last", type=_parse_last, default=DEFAULT_LAST_ROWS, help="recent rows to show")
    parser.add_argument("--follow", action="store_true", help="stream appended rows")
    parser.add_argument("--seconds", type=_parse_seconds, default=None, help="bounded follow duration")
    parser.add_argument("--live", action="store_true", help="follow with a live session marker")
    options = parser.parse_args(arguments)
    follow = bool(options.follow or options.live)
    if options.seconds is not None and not follow:
        raise CliError
    if not isinstance(options.logs, str) or not options.logs.strip() or "\x00" in options.logs:
        raise CliError
    try:
        directory = Path(options.logs).expanduser()
    except (RuntimeError, ValueError) as error:
        raise CliError from error
    return Configuration(directory, int(options.last), follow, options.seconds, bool(options.live))


def _load_projector() -> RowProjector | None:
    try:
        from .summary import project
    except ImportError:
        return None
    return project


def _write_status(stream: TextIO, message: str) -> bool:
    try:
        stream.write(f"debug: {message}\n")
        stream.flush()
    except (OSError, ValueError):
        return False
    return True


def _serialize(row: RawRow) -> str | None:
    try:
        return json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return None


def _write_row(row: RawRow, runtime: Runtime) -> bool:
    line = _serialize(row)
    if line is None:
        return True
    try:
        runtime.stdout.write(line + "\n")
        runtime.stdout.flush()
    except (OSError, ValueError):
        return False
    return True


def _emit_rows(rows: Sequence[RawRow], runtime: Runtime) -> int:
    for row in rows:
        if not _write_row(row, runtime):
            break
    return 0


def _next_pause(plan: _FollowPlan, next_heartbeat: float | None, now: float) -> float:
    delay = FOLLOW_POLL_SECONDS
    if plan.deadline is not None:
        delay = min(delay, max(0.0, plan.deadline - now))
    if next_heartbeat is not None:
        delay = min(delay, max(0.0, next_heartbeat - now))
    return delay


def _deadline_reached(plan: _FollowPlan, now: float) -> bool:
    return plan.deadline is not None and now >= plan.deadline


def _refresh_if_due(plan: _FollowPlan, next_heartbeat: float | None, now: float) -> float | None:
    lease = plan.lease
    if lease is None or next_heartbeat is None or now < next_heartbeat:
        return next_heartbeat
    lease.refresh()
    return now + HEARTBEAT_INTERVAL_SECONDS


def _publish_rows(
    plan: _FollowPlan, next_heartbeat: float | None, elapsed: Callable[[], float]
) -> tuple[int | None, float | None]:
    for row in plan.follower.poll():
        now = elapsed()
        if _deadline_reached(plan, now):
            _write_status(plan.runtime.stderr, "stopped after bounded duration")
            return 0, next_heartbeat
        next_heartbeat = _refresh_if_due(plan, next_heartbeat, now)
        if not _write_row(row, plan.runtime):
            return 0, next_heartbeat
    return None, next_heartbeat


def _run_follow(plan: _FollowPlan) -> int:
    runtime = plan.runtime
    elapsed = _elapsed_clock(runtime)
    next_heartbeat = None if plan.lease is None else elapsed() + HEARTBEAT_INTERVAL_SECONDS
    try:
        while True:
            now = elapsed()
            if _deadline_reached(plan, now):
                _write_status(runtime.stderr, "stopped after bounded duration")
                return 0
            next_heartbeat = _refresh_if_due(plan, next_heartbeat, now)
            exit_code, next_heartbeat = _publish_rows(plan, next_heartbeat, elapsed)
            if exit_code is not None:
                return exit_code
            if _deadline_reached(plan, elapsed()):
                _write_status(runtime.stderr, "stopped after bounded duration")
                return 0
            runtime.sleep(_next_pause(plan, next_heartbeat, elapsed()))
    except LeaseLost:
        _write_status(runtime.stderr, "live debug marker was lost")
        return 1


def _follow(configuration: Configuration, projector: RowProjector, runtime: Runtime) -> int:
    follower = LogFollower(configuration.logs_directory, projector)
    lease: MarkerLease | None = None
    try:
        if configuration.live:
            lease = MarkerLease(configuration.logs_directory, runtime.clock)
            try:
                lease.acquire()
            except LeaseConflict:
                _write_status(runtime.stderr, "another live debug session is active")
                return 1
            except LeaseUnsafe:
                _write_status(runtime.stderr, "debug marker is unavailable or unsafe")
                return 1
        elapsed = _elapsed_clock(runtime)
        deadline = None if configuration.seconds is None else elapsed() + configuration.seconds
        _write_status(runtime.stderr, "following debug logs; press Ctrl+C to stop")
        return _run_follow(_FollowPlan(follower, lease, runtime, deadline))
    except KeyboardInterrupt:
        _write_status(runtime.stderr, "stopped")
        return 0
    finally:
        follower.close()
        if lease is not None:
            try:
                lease.release()
            except LeaseError:
                _write_status(runtime.stderr, "debug marker cleanup failed")


def main(
    arguments: Sequence[str] | None = None,
    projector: RowProjector | None = None,
    runtime: Runtime | None = None,
) -> int:
    """Run the debug log reader command."""
    output = runtime if runtime is not None else default_runtime()
    try:
        configuration = parse_arguments(arguments)
    except CliError:
        _write_status(output.stderr, "invalid arguments")
        return 2
    selected = projector if projector is not None else _load_projector()
    if selected is None:
        _write_status(output.stderr, "summary is unavailable")
        return 1
    try:
        if configuration.follow:
            return _follow(configuration, selected, output)
        rows = read_recent(configuration.logs_directory, selected, configuration.last)
        return _emit_rows(rows, output)
    except KeyboardInterrupt:
        _write_status(output.stderr, "stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
