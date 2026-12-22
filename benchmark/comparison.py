from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

MIN_RUNS = 3

# The metrics a run may report. The outcome ones measure what the task itself achieved; the stage
# ones measure the setup or a redirect, which must never be folded into the outcome.
OUTCOME_METRICS = ("seconds", "moves", "ms_first_action", "ms_done", "cost_usd", "confirmations",
                   "false_activations", "no_effect_steps")
STAGE_METRICS = ("setup_seconds", "setup_failed", "redirect_count")


@dataclass(frozen=True)
class Sample:
    id: str
    ok: bool | None
    outcome: dict[str, float | None]
    stage: dict[str, float | None]
    language: str = ""


@dataclass(frozen=True)
class MetricSummary:
    name: str
    run_values: tuple[float | None, ...]
    minimum: float | None
    median: float | None
    maximum: float | None

    @property
    def present(self) -> int:
        """How many runs reported this metric at all."""
        return sum(1 for value in self.run_values if value is not None)

    def missing_runs(self) -> tuple[int, ...]:
        """The runs (by index) that did not report this metric."""
        return tuple(index for index, value in enumerate(self.run_values) if value is None)


@dataclass(frozen=True)
class IdSummary:
    id: str
    ok_runs: tuple[bool | None, ...]
    runs_missing: tuple[int, ...]
    outcome: dict[str, MetricSummary]
    stage: dict[str, MetricSummary]

    @property
    def matched(self) -> bool:
        """Whether every run reported this id."""
        return not self.runs_missing


def sample_from_mapping(row: object, source: str = "", language: str = "") -> Sample:
    """One benchmark result or task row as a sample, reading only the keys it carries.

    Args:
        row: A mapping with at least an id, as benchmark/out writes it.
        source: Where the row came from, for the error message.
        language: Language of the enclosing task file or command group.

    Returns:
        The sample, with outcome and stage metrics kept apart.

    Raises:
        ValueError: If the row is not a mapping or has no id.
    """
    if not isinstance(row, dict):
        raise ValueError(f"{source}: a result row is not a mapping")

    identifier = row.get("id")
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError(f"{source}: a result row has no id")

    language = language or row.get("lang", "")
    if not isinstance(language, str):
        raise ValueError(f"{source}: invalid language")

    stage = {name: _as_number(row[name]) for name in STAGE_METRICS if name in row}
    if stage.get("setup_failed") == 1:
        return Sample(identifier, None, {}, stage, language)

    outcome = {name: _as_number(row[name]) for name in OUTCOME_METRICS if name in row}

    return Sample(identifier, _as_bool(row.get("ok")), outcome, stage, language)


def summarize_runs(runs: Sequence[Sequence[Sample]]) -> list[IdSummary]:
    """Summarize the same ids across several runs, with min, median and max per metric.

    Args:
        runs: One sequence of samples per run, in run order.

    Returns:
        One summary per id, in the order the ids first appear.

    Raises:
        ValueError: If one run reports the same id twice.
    """
    per_id: dict[tuple[str, str], dict[int, Sample]] = {}

    for run_index, run in enumerate(runs):
        for sample in run:
            known = per_id.setdefault((sample.language, sample.id), {})
            if run_index in known:
                raise ValueError(f"run {run_index + 1} has the id {sample.id!r} twice")
            known[run_index] = sample

    return [_summarize_id(f"{language}:{identifier}" if language else identifier, samples, len(runs))
            for (language, identifier), samples in per_id.items()]


def uncaptured_metrics(summaries: Sequence[IdSummary]) -> tuple[str, ...]:
    """The known metrics that no run reported, named so a missing value is never read as zero."""
    captured = {name for summary in summaries for name in (*summary.outcome, *summary.stage)}
    return tuple(name for name in (*OUTCOME_METRICS, *STAGE_METRICS) if name not in captured)


def samples_of(document: object, source: str = "") -> list[Sample]:
    """The samples of one benchmark result document, in either output shape.

    Args:
        document: A parsed benchmark/out JSON document (task mode or command mode).
        source: Where the document came from, for the error message.

    Returns:
        One sample per task result or command row.

    Raises:
        ValueError: If the document is neither shape.
    """
    if not isinstance(document, dict):
        raise ValueError(f"{source}: not a benchmark result document")

    tasks = document.get("tasks")
    if "tasks" in document:
        if not isinstance(tasks, list) or "results" in document:
            raise ValueError(f"{source}: invalid task document")

        return [sample_from_mapping(task, source, document.get("lang", "")) for task in tasks]

    results = document.get("results")
    if not isinstance(results, list):
        raise ValueError(f"{source}: no tasks and no results")

    samples: list[Sample] = []
    for group in results:
        if not isinstance(group, dict) or not isinstance(group.get("rows"), list):
            raise ValueError(f"{source}: each command group needs a rows list")

        samples.extend(sample_from_mapping(row, source, group.get("lang", "")) for row in group["rows"])

    return samples


def _summarize_id(identifier: str, per_run: dict[int, Sample], run_count: int) -> IdSummary:
    samples = tuple(per_run.get(index) for index in range(run_count))
    missing = tuple(index for index, sample in enumerate(samples) if sample is None)
    ok_runs = tuple(sample.ok if sample is not None else None for sample in samples)
    return IdSummary(identifier, ok_runs, missing, _summarize_section(samples, OUTCOME_METRICS),
                     _summarize_section(samples, STAGE_METRICS))


def _summarize_section(samples: tuple[Sample | None, ...], names: Sequence[str]) -> dict[str, MetricSummary]:
    collected: dict[str, MetricSummary] = {}
    for name in names:
        values = tuple(_metric_of(sample, name) for sample in samples)
        present = [measurement for measurement in values if measurement is not None]
        if present:
            collected[name] = MetricSummary(name, values, min(present), statistics.median(present), max(present))

    return collected


def _metric_of(sample: Sample | None, name: str) -> float | None:
    if sample is None:
        return None
    if name in sample.stage:
        return sample.stage[name]
    return sample.outcome.get(name)


def _as_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _as_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None
