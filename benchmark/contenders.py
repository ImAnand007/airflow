from __future__ import annotations

import argparse
import itertools
import os
from collections.abc import Sequence

from benchmark.comparison import MIN_RUNS
from benchmark.comparison_capture import format_cost
from benchmark.comparison_report import fmt_number, read_samples
from benchmark.paired import (LATENCY_METRIC, Key, Candidate, CandidateSummary, PairSummary,
                              compare_pair, shared_task_keys, summarize_candidate)

CANDIDATE_VALUES = MIN_RUNS + 1


def main(argv: Sequence[str] | None = None) -> int:
    """Print the offline comparison of the named candidates, reading only the files given."""
    instructions = _parse(argv)

    try:
        candidates = _load_candidates(instructions.candidate)
        report = render(candidates)
    except (OSError, ValueError) as error:
        raise SystemExit(f"contenders: {error}") from error

    print(report)
    return 0


def render(candidates: Sequence[Candidate]) -> str:
    """The whole comparison: one row per candidate, then one row per pair.

    Args:
        candidates: The named models, each with three runs over the same tasks.

    Returns:
        The report text.
    """
    keys = shared_task_keys(candidates)
    summaries = [summarize_candidate(candidate, keys) for candidate in candidates]

    lines = _header(len(keys), len(candidates))
    lines.extend(_candidate_section(summaries))
    lines.extend(_unknown_cost_note(summaries))
    lines.extend(_pair_section(candidates, keys))

    return "\n".join(lines)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.contenders",
        description="Offline paired comparison of benchmark models, three result files each.")
    parser.add_argument("--candidate", nargs=CANDIDATE_VALUES, action="append", required=True,
                        metavar=("NAME", *("FILE",) * MIN_RUNS),
                        help="a model name followed by its three run result files")
    return parser.parse_args(argv)


def _load_candidates(groups: Sequence[Sequence[str]]) -> list[Candidate]:
    if len(groups) < 2:
        raise ValueError("give at least two candidates to compare")

    if len({group[0] for group in groups}) != len(groups):
        raise ValueError("candidate names must be unique")

    candidates: list[Candidate] = []
    used: set[str] = set()
    for group in groups:
        name, files = group[0], list(group[1:])
        _refuse_repeated_runs(name, files, used)
        runs = tuple(tuple(read_samples(path)) for path in files)
        candidates.append(Candidate(name, runs))

    return candidates


def _refuse_repeated_runs(name: str, files: Sequence[str], used: set[str]) -> None:
    resolved = [os.path.realpath(path) for path in files]
    if len(set(resolved)) != len(resolved):
        raise ValueError(f"{name}: the three runs must be three different files")
    if used.intersection(resolved):
        raise ValueError(f"{name}: a run file is already used by another candidate")

    used.update(resolved)


def _header(task_count: int, candidate_count: int) -> list[str]:
    return ["# contenders", "",
            f"tasks: {task_count} shared by {candidate_count} candidates, {MIN_RUNS} runs each",
            f"latency: {LATENCY_METRIC} in milliseconds, pooled over scored runs", ""]


def _candidate_section(summaries: Sequence[CandidateSummary]) -> list[str]:
    lines = ["## candidates", "",
             "| candidate | stable | accuracy | latency median | latency p90 | total usd | "
             "usd per success | setup failed |",
             "|---|---|---|---|---|---|---|---|"]
    lines.extend(_candidate_row(summary) for summary in summaries)
    return lines


def _candidate_row(summary: CandidateSummary) -> str:
    stable = f"{summary.stable_successes}/{summary.task_count}"
    return (f"| {summary.name} | {stable} | {_fraction(summary.accuracy)} | "
            f"{fmt_number(summary.latency_median)} | {fmt_number(summary.latency_p90)} | "
            f"{format_cost(summary.total_cost_usd)} | {format_cost(summary.cost_per_success)} | "
            f"{summary.setup_failures} |")


def _unknown_cost_note(summaries: Sequence[CandidateSummary]) -> list[str]:
    unknown = [summary.name for summary in summaries if summary.total_cost_usd is None]
    if not unknown:
        return []

    return ["", "unknown cost in at least one scored run: " + ", ".join(unknown)]


def _pair_section(candidates: Sequence[Candidate], keys: Sequence[Key]) -> list[str]:
    lines = ["", "## paired", "",
             "wins and losses are for the first candidate of each pair; a task is a win when it "
             "succeeded in more runs, and setup failures are not comparable", "",
             "| pair | wins | losses | ties | not comparable |",
             "|---|---|---|---|---|"]
    lines.extend(_pair_row(compare_pair(left, right, keys))
                 for left, right in itertools.combinations(candidates, 2))
    return lines


def _pair_row(pair: PairSummary) -> str:
    return (f"| {pair.left} vs {pair.right} | {pair.wins} | {pair.losses} | {pair.ties} | "
            f"{pair.incomparable} |")


def _fraction(value: float | None) -> str:
    if value is None:
        return "-"

    return f"{value:.3f}"


if __name__ == "__main__":
    raise SystemExit(main())
