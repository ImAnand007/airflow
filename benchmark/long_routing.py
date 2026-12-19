from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Protocol

from benchmark.challenges.catalog import LANGUAGES, catalog
from benchmark.challenges.desktop import router
from benchmark.paired import percentile
from benchmark.routing_latency import NANOSECONDS_PER_MILLISECOND, PERCENTAGES
from runtime.fast import Step


class RoutingRules(Protocol):
    def parse(self, text: str, code: str, final: bool = False, quiet_ms: float = 0.0,
              site: str | None = None) -> list[Step]:
        """Return the routing steps for a command."""

    def is_task(self, steps: list[Step], text: str, code: str) -> bool:
        """Return whether the routed command is a multi-step task."""


class PlanRequest(Protocol):
    language: str
    command: str


@dataclass(frozen=True)
class LatencySummary:
    count: int
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    mean_ms: float | None


@dataclass(frozen=True)
class LongRoutingReport:
    tasks: int
    repeats: int
    count: int
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    mean_ms: float | None
    digest: str


def summarize_latencies(durations_ms: Sequence[float]) -> LatencySummary:
    """Summarize every measurement, keeping the first call in the distribution."""
    if not durations_ms:
        return LatencySummary(0, None, None, None, None)

    p50, p95, p99 = (percentile(durations_ms, percent) for percent in PERCENTAGES)
    mean = round(math.fsum(durations_ms) / len(durations_ms), 1)

    return LatencySummary(len(durations_ms), p50, p95, p99, mean)


def measure_long_routing(tasks: Sequence[PlanRequest], repeats: int = 1,
                         nanosecond_clock: Callable[[], int] = time.perf_counter_ns,
                         router_for_language: Callable[[str], RoutingRules] = router) -> LongRoutingReport:
    """Measure final parsing and task detection over the fixture plan challenges."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1")

    rules_by_language = {language: router_for_language(language)
                         for language in sorted({task.language for task in tasks})}
    durations_ms: list[float] = []
    digest = ""
    for repeat in range(repeats):
        current_digest = _measure_repeat(tasks, rules_by_language, durations_ms, nanosecond_clock)
        if repeat and current_digest != digest:
            raise ValueError("routing output changed across repeats")
        digest = current_digest

    summary = summarize_latencies(durations_ms)

    return LongRoutingReport(len(tasks), repeats, summary.count, summary.p50_ms, summary.p95_ms,
                             summary.p99_ms, summary.mean_ms, digest)


def _measure_repeat(tasks: Sequence[PlanRequest], rules_by_language: dict[str, RoutingRules],
                    durations_ms: list[float], nanosecond_clock: Callable[[], int]) -> str:
    hasher = hashlib.sha256()
    hasher.update(b"[")
    for index, task in enumerate(tasks):
        if index:
            hasher.update(b",")

        steps, is_task, elapsed_ms = _time_route(task, rules_by_language[task.language], nanosecond_clock)
        durations_ms.append(elapsed_ms)
        entry = {"steps": [asdict(step) for step in steps], "is_task": is_task}
        hasher.update(_canonical_json(entry))
    hasher.update(b"]")

    return hasher.hexdigest()


def _time_route(task: PlanRequest, rules: RoutingRules,
                nanosecond_clock: Callable[[], int]) -> tuple[list[Step], bool, float]:
    start = nanosecond_clock()
    steps = rules.parse(task.command, task.language, final=True)
    is_task = rules.is_task(steps, task.command, task.language)
    elapsed_ms = (nanosecond_clock() - start) / NANOSECONDS_PER_MILLISECOND

    return steps, is_task, elapsed_ms


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=_json_default).encode("utf-8")


def _json_default(value: object) -> object:
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, frozenset):
        return sorted(value)

    raise TypeError(f"unsupported routing value: {type(value).__name__}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.long_routing",
        description="Measure offline final routing and task detection over every fixture plan challenge.")
    parser.add_argument("--repeats", type=int, default=1,
                        help="number of passes over the 814 plan challenges")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Print the long routing benchmark summary as JSON."""
    parser = _parser()
    options = parser.parse_args(argv)
    if options.repeats < 1:
        parser.error("repeats must be at least 1")

    tasks = [task for language in LANGUAGES for task in catalog(language)]
    report = measure_long_routing(tasks, options.repeats)
    print(json.dumps(asdict(report), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
