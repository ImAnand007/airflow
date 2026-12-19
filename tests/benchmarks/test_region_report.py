from __future__ import annotations

from collections.abc import Sequence

import pytest

from benchmark.regions.fixtures import CHANGE_DELETE, CHANGE_NEW, CHANGE_OLD, Change
from benchmark.regions.geometry import BoxedLabel, Label
from benchmark.regions.measure import run_trial
from benchmark.regions.report import summarize_scale
from benchmark.regions.schema import FrameReading, MeasuredRun, RegionReading, TrialSetup
from benchmark.vision_scene import Scene


def _scene(scale: int = 2) -> Scene:
    return Scene(
        name="fake", scale=scale, image=None, frame=(0.0, 0.0, 200.0, 120.0),
        image_width=200 * scale, image_height=120 * scale, labels=(), bitmap=None,
    )


def _label(text: str, left: float = 10.0, top: float = 10.0) -> BoxedLabel:
    return BoxedLabel(text=text, frame=(left, top, 40.0, 10.0))


def _whole(labels: list[BoxedLabel], elapsed_ms: float = 12.0) -> FrameReading:
    return FrameReading(labels=labels, elapsed_ms=elapsed_ms)


def _region(labels: list[BoxedLabel], label_count: int = 0, elapsed_ms: float = 8.0) -> RegionReading:
    return RegionReading(labels=labels, region_label_count=label_count, elapsed_ms=elapsed_ms)


def _run(change: Change, whole: FrameReading, incremental: RegionReading) -> MeasuredRun:
    return MeasuredRun(change=change, whole=whole, incremental=incremental)


def _unused_reader(image: object, frame: Sequence[float]) -> list[Label]:
    raise AssertionError("an invalid setup must fail before reading any frame")


def test_empty_whole_and_incremental_reading_is_not_strict_parity() -> None:
    change = Change(0, CHANGE_OLD, "Save", "Save")
    runs = [_run(change, _whole([]), _region([]))]

    summary = summarize_scale(_scene(), runs)

    assert summary.strict_parity_runs == 0
    assert summary.strict_parity_failures == 1
    assert summary.nonempty_full_passes == 0


def test_clean_nonempty_runs_pass_every_strict_parity_check() -> None:
    change = Change(0, CHANGE_OLD, "Save", "Save")
    labels = [_label("Save"), _label("Cancel", left=80.0)]
    run = _run(change, _whole(labels), _region(labels))

    summary = summarize_scale(_scene(), [run, run])

    assert summary.strict_parity_runs == 2
    assert summary.strict_parity_failures == 0
    assert summary.nonempty_full_passes == 2
    assert summary.missing_labels == 0
    assert summary.stale_labels == 0
    assert summary.mispositioned_labels == 0
    assert summary.old_text_retained == 0


def test_new_text_runs_count_presence_in_whole_and_incremental() -> None:
    cases = [
        (Change(0, CHANGE_NEW, "Save", "Send"), [_label("Send")], [_label("Send")]),
        (Change(1, CHANGE_NEW, "Open", "Close"), [_label("Close")], [_label("Open")]),
        (Change(2, CHANGE_NEW, "Copy", "Paste"), [_label("Other")], [_label("Paste")]),
        (Change(3, CHANGE_OLD, "Save", "Save"), [_label("Save")], [_label("Save")]),
    ]
    runs = [_run(change, _whole(whole), _region(incremental)) for change, whole, incremental in cases]

    summary = summarize_scale(_scene(), runs)

    assert summary.new_text_runs == 3
    assert summary.new_text_present_in_whole == 2
    assert summary.new_text_present_in_incremental == 2


def test_replaced_text_with_stale_old_label_fails_strict_parity() -> None:
    change = Change(0, CHANGE_NEW, "Save", "Send")
    run = _run(change, _whole([_label("Send")]), _region([_label("Send"), _label("Save")]))

    summary = summarize_scale(_scene(), [run])

    assert summary.strict_parity_runs == 0
    assert summary.strict_parity_failures == 1
    assert summary.stale_labels == 1
    assert summary.old_text_retained == 1


def test_deleted_runs_count_region_labels_and_stale_old_retention() -> None:
    clean_change = Change(0, CHANGE_DELETE, "Save", None)
    stale_change = Change(1, CHANGE_DELETE, "Save", None)
    clean_run = _run(clean_change, _whole([_label("Cancel")]), _region([_label("Cancel")]))
    stale_run = _run(stale_change, _whole([_label("Cancel")]),
                     _region([_label("Cancel"), _label("Save")], label_count=2))

    summary = summarize_scale(_scene(), [clean_run, stale_run])

    assert summary.deleted_runs == 2
    assert summary.deleted_band_output_labels == 2
    assert summary.deleted_runs_with_old_text_retained == 1
    assert summary.strict_parity_runs == 1
    assert summary.stale_labels == 1
    assert summary.old_text_retained == 1


def test_summary_counts_missing_stale_and_mispositioned_labels() -> None:
    runs = [
        _run(Change(0, CHANGE_OLD, "Save", "Save"), _whole([_label("Save")]), _region([])),
        _run(Change(1, CHANGE_OLD, "Extra", "Extra"), _whole([]), _region([_label("Extra")])),
        _run(
            Change(2, CHANGE_OLD, "Send", "Send"),
            _whole([_label("Send")]),
            _region([_label("Send", left=60.0)]),
        ),
    ]

    summary = summarize_scale(_scene(), runs)

    assert summary.missing_labels == 1
    assert summary.stale_labels == 1
    assert summary.mispositioned_labels == 1
    assert summary.max_center_error_points >= 50.0
    assert summary.strict_parity_runs == 0
    assert summary.strict_parity_failures == 3


def test_summary_percentiles_use_whole_and_region_elapsed_times() -> None:
    change = Change(0, CHANGE_OLD, "Save", "Save")
    runs = [
        _run(change, _whole([], elapsed_ms=10.0), _region([], elapsed_ms=4.0)),
        _run(change, _whole([], elapsed_ms=20.0), _region([], elapsed_ms=6.0)),
    ]

    summary = summarize_scale(_scene(), runs)

    assert summary.whole_p50_ms == 15.0
    assert summary.whole_p95_ms == 19.5
    assert summary.incremental_p50_ms == 5.0
    assert summary.incremental_p95_ms == 5.9


@pytest.mark.parametrize(
    ("runs", "warm_up_runs", "message"),
    [
        (0, 0, "runs must be at least one"),
        (-1, 0, "runs must be at least one"),
        (1, -1, "warm_up_runs must not be negative"),
    ],
)
def test_invalid_setup_fails_before_reading_any_frame(runs: int, warm_up_runs: int, message: str) -> None:
    setup = TrialSetup(runs=runs, warm_up_runs=warm_up_runs, reader=_unused_reader)

    with pytest.raises(ValueError, match=message):
        run_trial(setup)
