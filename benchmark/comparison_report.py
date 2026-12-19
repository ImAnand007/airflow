from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from benchmark.comparison import (MIN_RUNS, IdSummary, MetricSummary, Sample, samples_of, summarize_runs,
                                  uncaptured_metrics)


def read_samples(path: str) -> list[Sample]:
    """Read one benchmark result file, the only thing this tool touches, and return its samples."""
    with open(path, encoding="utf-8") as file:
        document = json.load(file)
    return samples_of(document, path)


def fmt_number(value: float | None) -> str:
    """A number as the report prints it, or a dash when the run did not report it."""
    if value is None:
        return "-"

    if float(value).is_integer():
        return str(int(value))

    return str(value)


def fmt_ok(value: bool | None) -> str:
    """A pass, a fail or a dash, in the benchmark's own vocabulary."""
    if value is None:
        return "-"
    return "ok" if value else "BAD"


def render(summaries: Sequence[IdSummary], labels: Sequence[str]) -> str:
    """The whole comparison as markdown: success, the outcome metrics and the stage metrics.

    Args:
        summaries: What summarize_runs returned.
        labels: One label per run, in run order.

    Returns:
        The report text.
    """
    lines = ["# comparison", "",
             "runs: " + ", ".join(f"{index + 1} = {label}" for index, label in enumerate(labels))]
    if len(labels) < MIN_RUNS:
        lines.append(f"note: fewer than {MIN_RUNS} runs, the spread is not complete")

    lines.append("")
    lines.extend(_success_section(summaries, labels))
    lines.append("")
    lines.extend(_metric_section(summaries, labels, "outcome (what the task achieved)",
                                 [summary.outcome for summary in summaries]))
    lines.append("")
    lines.extend(_metric_section(summaries, labels, "stage (setup or redirect, kept out of the outcome)",
                                 [summary.stage for summary in summaries]))

    unmatched = _unmatched_lines(summaries)
    if unmatched:
        lines.append("")
        lines.extend(unmatched)

    captured = uncaptured_metrics(summaries)
    if captured:
        lines.append("")
        lines.append("not captured in any run: " + ", ".join(captured))

    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the comparison of two or more benchmark result files, reading nothing else."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.comparison_report",
        description="Offline comparison of benchmark result files: min, median and max per id.")
    parser.add_argument("files", nargs="+", help="one benchmark/out JSON file per run")
    instructions = parser.parse_args(argv)

    runs = [read_samples(path) for path in instructions.files]
    print(render(summarize_runs(runs), instructions.files))
    return 0


def _success_section(summaries: Sequence[IdSummary], labels: Sequence[str]) -> list[str]:
    header = "| id | " + " | ".join(f"run {index + 1}" for index in range(len(labels))) + " | passed |"
    lines = ["## success", "", header, "|---|" + "---|" * (len(labels) + 1)]
    for summary in summaries:
        cells = " | ".join(fmt_ok(value) for value in summary.ok_runs)
        scored = [value for value in summary.ok_runs if value is not None]
        lines.append(f"| {summary.id} | {cells} | {sum(1 for value in scored if value)}/{len(scored)} |")
    return lines


def _metric_section(summaries: Sequence[IdSummary], labels: Sequence[str], title: str,
                    sections: Sequence[dict[str, MetricSummary]]) -> list[str]:
    header = ("| id | metric | " + " | ".join(f"run {index + 1}" for index in range(len(labels)))
              + " | min | median | max | missing |")
    lines = [f"## {title}", "", header, "|---|---|" + "---|" * (len(labels) + 4)]
    names = sorted({name for metrics in sections for name in metrics})
    for summary, metrics in zip(summaries, sections):
        for name in names:
            metric = metrics.get(name) or MetricSummary(name, (None,) * len(labels), None, None, None)
            lines.append(_metric_row(summary, metric))
    return lines


def _metric_row(summary: IdSummary, metric: MetricSummary) -> str:
    values = " | ".join(fmt_number(value) for value in metric.run_values)
    missing = ", ".join(f"run {index + 1}" for index in metric.missing_runs()) or "-"
    identifier = summary.id if summary.matched else f"{summary.id} (unmatched)"
    return (f"| {identifier} | {metric.name} | {values} | {fmt_number(metric.minimum)} | "
            f"{fmt_number(metric.median)} | {fmt_number(metric.maximum)} | {missing} |")


def _unmatched_lines(summaries: Sequence[IdSummary]) -> list[str]:
    lines = []
    for summary in summaries:
        if summary.runs_missing:
            runs = ", ".join(f"run {index + 1}" for index in summary.runs_missing)
            lines.append(f"{summary.id}: no sample in {runs}")
    return lines


if __name__ == "__main__":
    raise SystemExit(main())
