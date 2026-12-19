from __future__ import annotations

import argparse
import math
from collections.abc import Sequence
from dataclasses import dataclass

from benchmark.comparison_capture import format_cost
from benchmark.comparison_report import fmt_number
from benchmark.paired import PairSummary, percentile
from benchmark.quality import quality_table
from benchmark.reports import (
    LATENCY_METRIC, Configuration, Key, TaskRow, load_configurations, matched_configurations,
    read_report as read_report,
)

PERCENTILES = (50.0, 90.0)
METRIC_COLUMNS = ("success | latency p50 | latency p90 | total usd | usd per success | "
                  "cloud calls | setup failed |")


@dataclass(frozen=True)
class Summary:
    scored_runs: int
    successes: int
    setup_failures: int
    latency_p50: float | None
    latency_p90: float | None
    total_cost_usd: float | None
    cost_per_success: float | None
    cloud_calls: int | None


def summarize_rows(rows: Sequence[TaskRow]) -> Summary:
    """Summarize success, latency, cost and cloud calls over task rows."""
    scored = [row for row in rows if not row.setup_failed]
    successes = sum(1 for row in scored if row.ok)
    latencies = [row.latency_ms for row in scored if row.latency_ms is not None]
    costs = [row.cost_usd for row in scored]
    total_cost = None if not costs or any(cost is None for cost in costs) else math.fsum(
        cost for cost in costs if cost is not None)
    cost_per_success = None if total_cost is None or successes == 0 else total_cost / successes
    counts = [row.cloud_calls for row in scored]
    cloud_calls = None if not counts or any(count is None for count in counts) else sum(
        count for count in counts if count is not None)
    return Summary(len(scored), successes, len(rows) - len(scored), percentile(latencies, PERCENTILES[0]),
                   percentile(latencies, PERCENTILES[1]), total_cost, cost_per_success, cloud_calls)


def render(configurations: Sequence[Configuration], baseline: str | None = None) -> str:
    """Render the offline comparison of named routing configurations."""
    if len(configurations) < 2:
        raise ValueError("give at least two configurations to compare")
    indexes = matched_configurations(configurations)
    names = [configuration.name for configuration in configurations]
    baseline_name = names[0] if baseline is None else baseline
    if baseline_name not in names:
        raise ValueError(f"unknown baseline {baseline_name!r}")

    task_count = len({identifier for _, identifier in indexes[0]})
    repeat_count = len(next(iter(indexes[0].values())))
    lines = ["# routing", "",
             f"tasks: {task_count} shared by {len(configurations)} configurations in Spanish and English, "
             f"{repeat_count} repeats per language",
             f"latency: {LATENCY_METRIC} in milliseconds, pooled over scored runs",
             f"baseline: {baseline_name}",
             "cost per success: total cost of all scored runs divided by successes, failures included", ""]
    lines.extend(_summary_sections(configurations, indexes))
    unknown = [configuration.name for configuration, index in zip(configurations, indexes)
               if any(row.cost_usd is None and not row.setup_failed for row in _flatten(index))]
    if unknown:
        lines.extend(["", "unknown cost in at least one scored run: " + ", ".join(unknown)])
    lines.extend(quality_table({
        configuration.name: [row.quality for row in _flatten(index) if not row.setup_failed and row.quality]
        for configuration, index in zip(configurations, indexes)
    }))
    lines.extend(_baseline_section(configurations, indexes, baseline_name))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the offline comparison of the named routing configurations."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.routing",
        description="Offline comparison of named routing configurations from saved benchmark.tasks reports.")
    parser.add_argument("--configuration", "--group", nargs="+", action="append", required=True,
                        metavar="NAME FILE...", help="a configuration name followed by its repeated "
                        "Spanish and English report files")
    parser.add_argument("--baseline", default=None, help="configuration compared against (default: first)")
    instructions = parser.parse_args(argv)
    try:
        configurations = load_configurations(instructions.configuration)
        report = render(configurations, instructions.baseline)
    except (OSError, ValueError) as error:
        raise SystemExit(f"routing: {error}") from error

    print(report)
    return 0


def _flatten(index: dict[Key, tuple[TaskRow, ...]]) -> list[TaskRow]:
    return [row for rows in index.values() for row in rows]


def _metric_row(prefix: str, summary: Summary) -> str:
    rate = summary.successes / summary.scored_runs if summary.scored_runs else None
    success = "-" if rate is None else f"{rate:.3f} ({summary.successes}/{summary.scored_runs})"
    cloud_calls = "-" if summary.cloud_calls is None else str(summary.cloud_calls)
    return (f"| {prefix} | {success} | {fmt_number(summary.latency_p50)} | "
            f"{fmt_number(summary.latency_p90)} | {format_cost(summary.total_cost_usd)} | "
            f"{format_cost(summary.cost_per_success)} | {cloud_calls} | {summary.setup_failures} |")


def _summary_sections(configurations: Sequence[Configuration],
                      indexes: Sequence[dict[Key, tuple[TaskRow, ...]]]) -> list[str]:
    lines = ["## configurations", "", f"| configuration | {METRIC_COLUMNS}",
             "|---|---|---|---|---|---|---|---|"]
    for configuration, index in zip(configurations, indexes):
        lines.append(_metric_row(configuration.name, summarize_rows(_flatten(index))))
    lines.extend(["", "## by kind", "", f"| configuration | kind | {METRIC_COLUMNS}",
                  "|---|---|---|---|---|---|---|---|---|"])
    for configuration, index in zip(configurations, indexes):
        grouped: dict[str, list[TaskRow]] = {}
        for row in _flatten(index):
            for tag in row.tags:
                grouped.setdefault(tag, []).append(row)
        for tag, rows in sorted(grouped.items()):
            lines.append(_metric_row(f"{configuration.name} | {tag}", summarize_rows(rows)))
    return lines


def _baseline_section(configurations: Sequence[Configuration],
                      indexes: Sequence[dict[Key, tuple[TaskRow, ...]]],
                      baseline_name: str) -> list[str]:
    baseline_index = indexes[[configuration.name for configuration in configurations].index(baseline_name)]
    lines = ["", "## baseline", "",
             "recoveries are wins: the task succeeded in more repeats than the baseline; losses are "
             "regressions; setup failures are not comparable.", "",
             "| configuration vs baseline | recoveries (wins) | losses | ties | not comparable |",
             "|---|---|---|---|---|"]
    for configuration, index in zip(configurations, indexes):
        if configuration.name == baseline_name:
            continue
        outcomes = []
        for key in sorted(index):
            baseline_rows, rows = baseline_index[key], index[key]
            if any(row.setup_failed for row in (*baseline_rows, *rows)):
                outcomes.append(None)
                continue
            baseline_successes = sum(1 for row in baseline_rows if row.ok)
            successes = sum(1 for row in rows if row.ok)
            outcomes.append("win" if successes > baseline_successes else
                            "loss" if successes < baseline_successes else "tie")
        pair = PairSummary(configuration.name, baseline_name, outcomes.count("win"), outcomes.count("loss"),
                           outcomes.count("tie"), outcomes.count(None))
        lines.append(f"| {pair.left} vs {pair.right} | {pair.wins} | {pair.losses} | "
                     f"{pair.ties} | {pair.incomparable} |")
    return lines


if __name__ == "__main__":
    raise SystemExit(main())
