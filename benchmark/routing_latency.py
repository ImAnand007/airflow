from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

from benchmark.challenges.catalog import LANGUAGES
from benchmark.challenges.desktop import router
from benchmark.challenges.quick import Request, requests
from benchmark.paired import percentile
from runtime.fast import Router

PERCENTAGES = (50.0, 95.0, 99.0)
PARTIAL_QUIET_MS = 500.0
NANOSECONDS_PER_MILLISECOND = 1_000_000


@dataclass(frozen=True)
class LatencySummary:
    first_ms: float | None
    count: int
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None


@dataclass(frozen=True)
class LatencyReport:
    tasks: int
    repeats: int
    complete: LatencySummary
    partial: LatencySummary


def partial_prefixes(command: str) -> tuple[str, ...]:
    """Return each growing word prefix before the complete command."""
    words = command.split()

    return tuple(" ".join(words[:end]) for end in range(1, len(words)))


def summarize_latencies(durations_ms: Sequence[float]) -> LatencySummary:
    """Summarize p50, p95 and p99 over warm calls, with the first call kept apart."""
    if not durations_ms:
        return LatencySummary(None, 0, None, None, None)

    warm = durations_ms[1:]
    p50, p95, p99 = (percentile(warm, percent) for percent in PERCENTAGES)

    return LatencySummary(round(durations_ms[0], 1), len(warm), p50, p95, p99)


def measure_latency(tasks: Sequence[Request], repeats: int = 1,
                    nanosecond_clock: Callable[[], int] = time.perf_counter_ns) -> LatencyReport:
    """Measure final and incremental partial routing calls on the fixture desktop."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1")

    rules_by_language = {language: router(language) for language in sorted({task.lang for task in tasks})}
    complete_ms: list[float] = []
    partial_ms: list[float] = []
    for _ in range(repeats):
        for task in tasks:
            rules = rules_by_language[task.lang]
            partial_ms.extend(_partial_duration_ms(rules, task, nanosecond_clock))
            complete_ms.append(_complete_duration_ms(rules, task, nanosecond_clock))

    return LatencyReport(len(tasks), repeats, summarize_latencies(complete_ms), summarize_latencies(partial_ms))


def _partial_duration_ms(rules: Router, task: Request, nanosecond_clock: Callable[[], int]) -> list[float]:
    durations = []
    for prefix in partial_prefixes(task.command):
        start = nanosecond_clock()
        rules.parse(prefix, task.lang, quiet_ms=PARTIAL_QUIET_MS)
        durations.append(_milliseconds_since(nanosecond_clock, start))

    return durations


def _complete_duration_ms(rules: Router, task: Request, nanosecond_clock: Callable[[], int]) -> float:
    start = nanosecond_clock()
    rules.parse(task.command, task.lang, final=True)

    return _milliseconds_since(nanosecond_clock, start)


def _milliseconds_since(nanosecond_clock: Callable[[], int], start: int) -> float:
    return (nanosecond_clock() - start) / NANOSECONDS_PER_MILLISECOND


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.routing_latency",
        description="Measure offline routing latency over the fixture quick tasks and print a JSON summary.")
    parser.add_argument("--language", choices=LANGUAGES, help="only measure one language")
    parser.add_argument("--id", help="only measure the quick task with this id")
    parser.add_argument("--repeats", type=int, default=1, help="number of passes over the selected tasks")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Print the routing latency summary as JSON for the selected quick tasks."""
    parser = _parser()
    options = parser.parse_args(argv)
    if options.repeats < 1:
        parser.error("repeats must be at least 1")

    selected = [task for task in requests()
                if (options.language is None or task.lang == options.language)
                and (options.id is None or task.id == options.id)]
    if not selected:
        parser.error("unknown quick task")

    report = measure_latency(selected, options.repeats)
    print(json.dumps(asdict(report), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
