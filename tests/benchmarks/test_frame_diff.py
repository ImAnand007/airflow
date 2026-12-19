from __future__ import annotations

import json
import statistics
from dataclasses import asdict

import pytest
from PIL import Image

from benchmark import frame_diff


@pytest.fixture(scope="module")
def summary() -> frame_diff.BenchmarkSummary:
    return frame_diff.run_benchmark(warm_up_runs=0, runs=1)


def _case(summary: frame_diff.BenchmarkSummary, variant: str, scale: int) -> frame_diff.CaseSummary:
    return next(case for case in summary.cases if case.variant == variant and case.scale == scale)


def test_frames_with_identical_pixels_are_equal() -> None:
    first = Image.new("RGB", (32, 24), (10, 20, 30))
    second = Image.new("RGB", (32, 24), (10, 20, 30))

    assert frame_diff.frames_are_equal(first, second) is True


def test_frames_with_one_changed_pixel_are_not_equal() -> None:
    first = Image.new("RGB", (32, 24), (10, 20, 30))
    second = Image.new("RGB", (32, 24), (10, 20, 30))
    second.putpixel((5, 5), (250, 250, 250))

    assert frame_diff.frames_are_equal(first, second) is False


def test_frames_with_different_sizes_are_not_equal() -> None:
    first = Image.new("RGB", (32, 24), (10, 20, 30))
    second = first.resize((16, 12))

    assert frame_diff.frames_are_equal(first, second) is False


def test_benchmark_covers_every_scenario_at_both_window_scales(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    combinations = {(case.variant, case.scale) for case in summary.cases}

    assert combinations == {
        ("identical", 1),
        ("one-change", 1),
        ("resized", 1),
        ("identical", 2),
        ("one-change", 2),
        ("resized", 2),
    }


def test_identical_frames_are_equal_by_raw_and_rendered_comparison(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    for scale in (1, 2):
        case = _case(summary, "identical", scale)

        assert case.frames_equal is True
        assert case.renders_equal is True
        assert (case.candidate_width, case.candidate_height) == (
            case.reference_width,
            case.reference_height,
        )


def test_one_change_frames_are_unequal_by_raw_and_rendered_comparison(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    for scale in (1, 2):
        case = _case(summary, "one-change", scale)

        assert case.frames_equal is False
        assert case.renders_equal is False
        assert (case.candidate_width, case.candidate_height) == (
            case.reference_width,
            case.reference_height,
        )


def test_resized_frames_are_unequal_by_raw_and_rendered_comparison(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    for scale in (1, 2):
        case = _case(summary, "resized", scale)

        assert case.frames_equal is False
        assert case.renders_equal is False
        assert (case.candidate_width, case.candidate_height) != (
            case.reference_width,
            case.reference_height,
        )


def test_benchmark_reports_cost_and_savings_for_every_scenario(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    for case in summary.cases:
        assert case.equality_median_ms >= 0
        assert case.equality_p95_ms >= case.equality_median_ms
        assert case.rendering_median_ms >= 0
        assert case.rendering_p95_ms >= case.rendering_median_ms
        assert case.reuse_median_ms >= case.equality_median_ms
        assert len(case.equality_runs_ms) == 1
        assert len(case.rendering_runs_ms) == 1
        assert len(case.reuse_runs_ms) == 1


def test_reuse_accounting_matches_measured_work_for_every_case(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    for case in summary.cases:
        expected_reuse_ms = [
            equality if case.frames_equal else equality + rendering
            for equality, rendering in zip(case.equality_runs_ms, case.rendering_runs_ms)
        ]
        expected_saved_ms = [
            rendering - reuse
            for rendering, reuse in zip(case.rendering_runs_ms, case.reuse_runs_ms)
        ]

        assert case.reuse_runs_ms == pytest.approx(expected_reuse_ms, abs=0.002)
        assert case.reuse_median_ms == pytest.approx(statistics.median(expected_reuse_ms), abs=0.002)
        assert case.saved_median_ms == pytest.approx(statistics.median(expected_saved_ms), abs=0.002)


@pytest.mark.parametrize(
    ("frames_equal", "equality_ms", "rendering_ms", "reuse_ms", "saved_ms"),
    [
        (True, 1.0, 10.0, 1.0, 9.0),
        (True, 12.0, 10.0, 12.0, -2.0),
        (False, 1.0, 10.0, 11.0, -1.0),
        (False, 0.5, 8.0, 8.5, -0.5),
    ],
)
def test_reuse_accounting_with_deterministic_clocks_covers_extra_cost(
    frames_equal: bool,
    equality_ms: float,
    rendering_ms: float,
    reuse_ms: float,
    saved_ms: float,
) -> None:
    calculated_reuse_ms = frame_diff._reuse_ms(frames_equal, equality_ms, rendering_ms)

    assert calculated_reuse_ms == pytest.approx(reuse_ms)
    assert frame_diff._saved_ms(rendering_ms, calculated_reuse_ms) == pytest.approx(saved_ms)


def test_benchmark_summary_serializes_costs_and_exact_equality_flags(
    summary: frame_diff.BenchmarkSummary,
) -> None:
    reported = json.loads(json.dumps(asdict(summary)))

    assert reported["equality_method"] == frame_diff.EQUALITY_METHOD
    assert reported["warm_up_runs"] == 0
    assert reported["measured_runs"] == 1
    for case in reported["cases"]:
        assert {"frames_equal", "renders_equal", "equality_median_ms", "rendering_median_ms"} <= set(case)
        assert {"reuse_median_ms", "saved_median_ms"} <= set(case)
