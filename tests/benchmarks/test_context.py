from __future__ import annotations

import pytest

from benchmark.speed.context import (
    FOCUSED,
    LATE,
    MENU,
    SELECTED,
    SPARSE,
    VARIANTS,
    ContextCase,
    ContextSummary,
    RenderMeasurement,
    run_benchmark,
)

Measurements = tuple[int, int, int, bool]


@pytest.fixture(scope="module")
def summary() -> ContextSummary:
    return run_benchmark()


def _case(summary: ContextSummary, variant: str) -> ContextCase:
    return next(case for case in summary.cases if case.variant == variant)


def _measurements(measurement: RenderMeasurement) -> Measurements:
    return (
        measurement.lines,
        measurement.characters,
        measurement.window_elements,
        measurement.has_target,
    )


@pytest.mark.parametrize(
    ("variant", "compressed", "uncompressed"),
    [
        (SPARSE, (45, 1784, 3, True), (262, 6259, 220, True)),
        (FOCUSED, (45, 1791, 3, True), (262, 6247, 220, False)),
        (SELECTED, (45, 1779, 3, True), (262, 6247, 220, False)),
        (MENU, (44, 1763, 2, True), (262, 6247, 220, False)),
        (LATE, (45, 1783, 3, True), (262, 6247, 220, False)),
    ],
)
def test_measured_context_lines_characters_and_target_are_reported(
    summary: ContextSummary,
    variant: str,
    compressed: Measurements,
    uncompressed: Measurements,
) -> None:
    case = _case(summary, variant)

    assert _measurements(case.compressed) == compressed
    assert _measurements(case.uncompressed) == uncompressed


@pytest.mark.parametrize(
    ("variant", "target_line"),
    [
        (SPARSE, '#301 button "Download invoice"'),
        (FOCUSED, '#301 textfield "Search query" focused'),
        (SELECTED, '#301 row "Draft" selected'),
        (MENU, '#1046 menu "Workspace > Export budget report" cmd+b'),
        (LATE, '#301 button "Archive release"'),
    ],
)
def test_current_screen_rendering_keeps_each_target(
    summary: ContextSummary,
    variant: str,
    target_line: str,
) -> None:
    case = _case(summary, variant)

    assert case.target_line == target_line
    assert case.compressed.has_target


def test_benchmark_covers_every_variant_reported(summary: ContextSummary) -> None:
    assert [case.variant for case in summary.cases] == list(VARIANTS)


def test_compressed_screens_keep_fewer_lines_and_characters_than_uncompressed(
    summary: ContextSummary,
) -> None:
    for case in summary.cases:
        assert case.compressed.lines < case.uncompressed.lines
        assert case.compressed.characters * 2 < case.uncompressed.characters
        assert case.compressed.window_elements < case.uncompressed.window_elements


def test_context_measurements_repeat_identically() -> None:
    assert run_benchmark() == run_benchmark()
