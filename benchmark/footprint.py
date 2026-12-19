from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass

from benchmark.residency import (DEFAULT_INTERVAL_IN_SECONDS, DEFAULT_SAMPLES, GIB, RSS_COLUMN, Footprint, Request,
                                 Sampler, Timer, collect, compare_recordings, parse_budget, parse_ps_output,
                                 recording_from_summary, summarize, tier_of)
from runtime import capacity

PS_PATH = "/bin/ps"


@dataclass(frozen=True)
class Machine:
    sampler: Sampler
    timer: Timer
    read_physical_memory: Callable[[], int | None]


@dataclass(frozen=True)
class Environment:
    physical_in_bytes: int | None
    settings: capacity.Settings


class PsSampler:
    def read_rss_in_bytes(self, pid: int) -> int | None:
        """The resident size the kernel reports for the process, or None.

        Only the numeric resident column is requested: the process command line is never read.
        """
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return None

        result = subprocess.run([PS_PATH, "-o", RSS_COLUMN, "-p", str(pid)],
                                capture_output=True, text=True, check=False)
        if result.returncode != 0:
            return None

        return parse_ps_output(result.stdout)


class MonotonicTimer:
    def now(self) -> float:
        """The current monotonic time in seconds."""
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        """Wait for the given number of seconds."""
        time.sleep(seconds)


def physical_memory_in_bytes() -> int | None:
    """The physical memory the kernel reports, or None when it cannot be read."""
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError):
        return None

    if pages <= 0 or page_size <= 0:
        return None

    return pages * page_size


def default_machine() -> Machine:
    """The real Mac: `ps` for the resident size and the kernel for the physical memory."""
    return Machine(PsSampler(), MonotonicTimer(), physical_memory_in_bytes)


def run_sampling(machine: Machine, request: Request) -> dict[str, object]:
    """Sample a running process and return its aggregate summary."""
    samples = collect(machine.sampler, machine.timer, request)
    footprint = summarize(samples)
    physical_in_bytes = machine.read_physical_memory()
    environment = Environment(physical_in_bytes, capacity.settings(lambda: physical_in_bytes))

    return build_summary(request, footprint, environment)


def build_summary(request: Request, footprint: Footprint, environment: Environment) -> dict[str, object]:
    """The aggregate summary of one run: numbers and the capacity tier, nothing about the process."""
    return {
        "pid": request.pid,
        "samples": footprint.samples,
        "readable_samples": footprint.readable_samples,
        "interval_in_seconds": request.budget.interval_in_seconds,
        "elapsed_in_seconds": round(footprint.elapsed_in_seconds, 3),
        "startup_in_mib": footprint.startup_in_mib,
        "peak_in_mib": footprint.peak_in_mib,
        "end_in_mib": footprint.end_in_mib,
        "physical_gib": _to_gib(environment.physical_in_bytes),
        "capacity_tier": tier_of(environment.settings),
    }


def print_comparison(first_path: str, second_path: str) -> None:
    """Print the differences between two saved summaries as JSON."""
    first = recording_from_summary(_read_json(first_path))
    second = recording_from_summary(_read_json(second_path))
    print(json.dumps(compare_recordings(first, second), ensure_ascii=False, indent=1))


def _to_gib(value_in_bytes: int | None) -> float | None:
    return None if value_in_bytes is None else round(value_in_bytes / GIB, 3)


def _read_json(path: str) -> object:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _request_from_arguments(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> Request:
    if isinstance(arguments.pid, bool) or not isinstance(arguments.pid, int) or arguments.pid <= 0:
        parser.error("--pid must be a positive process id")

    try:
        budget = parse_budget(arguments.interval, arguments.samples)
    except ValueError as error:
        parser.error(str(error))

    return Request(arguments.pid, budget)


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.footprint",
        description=("Passively sample the resident size of a running Freefall process on macOS and print an aggregate "
                     "JSON summary. RSS is not the physical footprint: it counts resident pages, not shared or "
                     "compressed memory, so it only compares runs of the same process."))
    parser.add_argument("--pid", type=int, default=None, help="process id of the running Freefall process")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_IN_SECONDS,
                        help="seconds between samples")
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLES, help="maximum number of samples")
    parser.add_argument("--compare", nargs=2, metavar=("FIRST", "SECOND"),
                        help="compare two saved summaries, for example an 8 and a 16 GiB recording")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _argument_parser()
    arguments = parser.parse_args(argv)
    if arguments.compare is not None:
        print_comparison(arguments.compare[0], arguments.compare[1])
        return 0

    request = _request_from_arguments(parser, arguments)
    print(json.dumps(run_sampling(default_machine(), request), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
