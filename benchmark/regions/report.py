from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from benchmark import paired
from benchmark.regions.fixtures import CHANGE_DELETE, CHANGE_NEW, Change
from benchmark.regions.geometry import BoxedLabel, ParityOutcome, evaluate_parity
from benchmark.regions.schema import MeasuredRun, ScaleSummary

if TYPE_CHECKING:
    from benchmark.vision_scene import Scene

P50_PERCENT = 50.0
P95_PERCENT = 95.0


def summarize_scale(scene: Scene, runs: Sequence[MeasuredRun]) -> ScaleSummary:
    """Summarize parity, new-text hits and deletion errors for one measured scale."""
    if len(runs) == 0:
        raise ValueError("runs must not be empty")

    parities = [evaluate_parity(run.whole.labels, run.incremental.labels, run.change) for run in runs]
    paired_runs = list(zip(runs, parities, strict=True))
    strict_passes = sum(1 for run, parity in paired_runs if _is_strict_pass(run, parity))
    nonempty_full = sum(1 for run in runs if len(run.whole.labels) > 0)
    deleted_runs = [run for run in runs if run.change.kind == CHANGE_DELETE]
    new_runs = [run for run in runs if _is_new_change_with_text(run.change)]
    whole_times = [run.whole.elapsed_ms for run in runs]
    incremental_times = [run.incremental.elapsed_ms for run in runs]
    new_whole_hits = sum(1 for run in new_runs if _contains_text(run.whole.labels, run.change.new_text))
    new_incremental_hits = sum(
        1 for run in new_runs if _contains_text(run.incremental.labels, run.change.new_text)
    )
    deletion_errors = sum(
        1
        for run, parity in paired_runs
        if run.change.kind == CHANGE_DELETE and parity.old_text_retained > 0
    )

    return ScaleSummary(
        scale=scene.scale,
        image_width=scene.image_width,
        image_height=scene.image_height,
        whole_p50_ms=_percentile(whole_times, P50_PERCENT),
        whole_p95_ms=_percentile(whole_times, P95_PERCENT),
        incremental_p50_ms=_percentile(incremental_times, P50_PERCENT),
        incremental_p95_ms=_percentile(incremental_times, P95_PERCENT),
        strict_parity_runs=strict_passes,
        strict_parity_failures=len(runs) - strict_passes,
        nonempty_full_passes=nonempty_full,
        missing_labels=sum(parity.missing_labels for parity in parities),
        stale_labels=sum(parity.stale_labels for parity in parities),
        mispositioned_labels=sum(parity.mispositioned_labels for parity in parities),
        old_text_retained=sum(parity.old_text_retained for parity in parities),
        max_center_error_points=max((parity.max_center_error_points for parity in parities), default=0.0),
        deleted_runs=len(deleted_runs),
        deleted_band_output_labels=sum(run.incremental.region_label_count for run in deleted_runs),
        new_text_runs=len(new_runs),
        new_text_present_in_whole=new_whole_hits,
        new_text_present_in_incremental=new_incremental_hits,
        deleted_runs_with_old_text_retained=deletion_errors,
    )


def _is_strict_pass(run: MeasuredRun, parity: ParityOutcome) -> bool:
    return (
        len(run.whole.labels) > 0
        and len(run.incremental.labels) > 0
        and parity.has_text_parity
        and parity.has_position_parity
        and parity.old_text_retained == 0
    )


def _is_new_change_with_text(change: Change) -> bool:
    return change.kind == CHANGE_NEW and change.new_text is not None


def _contains_text(labels: Sequence[BoxedLabel], text: str | None) -> bool:
    if text is None:
        return False

    return any(label.text == text for label in labels)


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("percentile needs at least one timing")

    return value
