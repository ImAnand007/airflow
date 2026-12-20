from __future__ import annotations

import pytest

from runtime.frames.measure import measure_image, render_table, synthetic_window
from runtime.frames.policy import policy_for

SMALL_WINDOW = (320, 200)
RUNS = 3
STAGE_NAMES = ("thumbnail", "gate", "encode", "total")


def test_the_synthetic_window_has_the_requested_size() -> None:
    image = synthetic_window(*SMALL_WINDOW)

    assert image.size == SMALL_WINDOW
    assert image.mode == "RGB"


def test_the_pipeline_timing_reports_every_stage() -> None:
    timing = measure_image(*SMALL_WINDOW, policy_for(), runs=RUNS)

    assert (timing.width, timing.height) == SMALL_WINDOW
    assert [stage.name for stage in timing.stages] == list(STAGE_NAMES)


def test_every_stage_reports_a_median_at_most_its_p95() -> None:
    timing = measure_image(*SMALL_WINDOW, policy_for(), runs=RUNS)

    for stage in timing.stages:
        assert stage.p95_in_ms >= stage.median_in_ms
        assert stage.median_in_ms >= 0.0


def test_the_total_is_measured_for_the_pipeline() -> None:
    timing = measure_image(*SMALL_WINDOW, policy_for(), runs=RUNS)

    total = next(stage for stage in timing.stages if stage.name == "total")

    assert total.p95_in_ms > 0.0


def test_the_table_lists_every_size_and_stage() -> None:
    timing = measure_image(*SMALL_WINDOW, policy_for(), runs=RUNS)

    table = render_table((timing,))

    assert "320x200" in table
    assert "thumbnail" in table
    assert "total" in table


def test_the_benchmark_needs_at_least_one_run() -> None:
    with pytest.raises(ValueError):
        measure_image(*SMALL_WINDOW, policy_for(), runs=0)
