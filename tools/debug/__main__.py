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

from .lease import HEARTBEAT_INTERVAL_SECONDS, LeaseConflict, LeaseLost, LeaseUnsafe, MarkerLease
from .reader import MAXIMUM_LAST_ROWS, LogFollower, RawRow, RowProjector, read_recent

DEFAULT_LOGS_DIRECTORY = "~/Library/Application Support/Freefall/core/logs"
DEFAULT_LAST_ROWS = 10
MAXIMUM_FOLLOW_SECONDS = 3600.0
FOLLOW_POLL_SECONDS = 0.2


class CliError(Exception):
    """Invalid command line options."""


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


@dataclass(frozen=True)
class _FollowPlan:
    follower: LogFollower
    lease: MarkerLease | None
    runtime: Runtime
    deadline: float | None


def default_runtime() -> Runtime:
    """Build the process streams and timing collaborators."""
    return Runtime(sys.stdout, sys.stderr, time.time, time.sleep)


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


def parse_arguments(argv: Sequence[str] | None = None) -> Configuration:
    """Parse and validate command line options."""
    parser = _Parser(prog="python -m tools.debug", add_help=True)
    parser.add_argument("--logs", default=DEFAULT_LOGS_DIRECTORY, help="Freefall logs directory")
    parser.add_argument("--last", type=_parse_last, default=DEFAULT_LAST_ROWS, help="recent rows to show")
    parser.add_argument("--follow", action="store_true", help="stream appended rows")
    parser.add_argument("--seconds", type=_parse_seconds, default=None, help="bounded follow duration")
    parser.add_argument("--live", action="store_true", help="follow with a live session marker")
    arguments = parser.parse_args(argv)
    follow = bool(arguments.follow or arguments.live)
    if arguments.seconds is not None and not follow:
        raise CliError
    if not isinstance(arguments.logs, str) or not arguments.logs.strip() or "\x00" in arguments.logs:
        raise CliError
    try:
        directory = Path(arguments.logs).expanduser()
    except (RuntimeError, ValueError) as error:
        raise CliError from error
    return Configuration(directory, int(arguments.last), follow, arguments.seconds, bool(arguments.live))


def _load_projector() -> RowProjector | None:
    try:
        from .summary import project
    except ImportError:
        return None
    return project


def _write_status(stream: TextIO, message: str) -> None:
    try:
        stream.write(f"debug: {message}\n")
        stream.flush()
    except (OSError, ValueError):
        pass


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


def _run_follow(plan: _FollowPlan) -> int:
    runtime = plan.runtime
    next_heartbeat = None if plan.lease is None else runtime.clock() + HEARTBEAT_INTERVAL_SECONDS
    while True:
        now = runtime.clock()
        if plan.deadline is not None and now >= plan.deadline:
            _write_status(runtime.stderr, "stopped after bounded duration")
            return 0
        if plan.lease is not None and next_heartbeat is not None and now >= next_heartbeat:
            try:
                plan.lease.refresh()
            except LeaseLost:
                _write_status(runtime.stderr, "live debug marker was lost")
                return 1
            next_heartbeat = now + HEARTBEAT_INTERVAL_SECONDS
        for row in plan.follower.poll():
            if not _write_row(row, runtime):
                return 0
        if plan.deadline is not None and runtime.clock() >= plan.deadline:
            _write_status(runtime.stderr, "stopped after bounded duration")
            return 0
        runtime.sleep(_next_pause(plan, next_heartbeat, runtime.clock()))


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
        deadline = None if configuration.seconds is None else runtime.clock() + configuration.seconds
        _write_status(runtime.stderr, "following debug logs; press Ctrl+C to stop")
        return _run_follow(_FollowPlan(follower, lease, runtime, deadline))
    except KeyboardInterrupt:
        _write_status(runtime.stderr, "stopped")
        return 0
    finally:
        follower.close()
        if lease is not None:
            lease.release()


def main(
    argv: Sequence[str] | None = None,
    projector: RowProjector | None = None,
    runtime: Runtime | None = None,
) -> int:
    """Run the debug log reader command."""
    output = runtime if runtime is not None else default_runtime()
    try:
        configuration = parse_arguments(argv)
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
