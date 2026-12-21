from __future__ import annotations

import pytest

from benchmark.speed.recognition import (
    BASE_HEIGHT,
    BASE_WIDTH,
    IDENTICAL,
    LOCALIZED,
    REMOTE,
    SCALES,
    SCROLL,
    SCROLL_OFFSET,
    SEAM,
    VARIANTS,
    ModeCounts,
    NormalizedLabel,
    RecognitionCase,
    RecognitionSummary,
    build_frames,
    run_benchmark,
)

Counts = tuple[int, int, int, int, int]


@pytest.fixture(scope="module")
def summary() -> RecognitionSummary:
    return run_benchmark()


def _case(summary: RecognitionSummary, variant: str, scale: int) -> RecognitionCase:
    return next(case for case in summary.cases if case.variant == variant and case.scale == scale)


def _counts(counts: ModeCounts) -> Counts:
    return counts.ocr_calls, counts.full_reads, counts.crop_reads, counts.crop_attempts, counts.input_pixels


def _assert_labels_match(actual: tuple[NormalizedLabel, ...], expected: tuple[NormalizedLabel, ...]) -> None:
    assert [text for text, _ in actual] == [text for text, _ in expected]
    for (_, actual_box), (_, expected_box) in zip(actual, expected, strict=True):
        assert actual_box == pytest.approx(expected_box, abs=1e-9)


@pytest.mark.parametrize(
    ("variant", "scale", "full", "incremental"),
    [
        (IDENTICAL, 1, (3, 3, 0, 0, 192000), (1, 1, 0, 0, 64000)),
        (IDENTICAL, 2, (3, 3, 0, 0, 768000), (1, 1, 0, 0, 256000)),
        (LOCALIZED, 1, (2, 2, 0, 0, 128000), (2, 1, 1, 1, 72960)),
        (LOCALIZED, 2, (2, 2, 0, 0, 512000), (2, 1, 1, 1, 270080)),
        (REMOTE, 1, (2, 2, 0, 0, 128000), (2, 2, 0, 0, 128000)),
        (REMOTE, 2, (2, 2, 0, 0, 512000), (2, 2, 0, 0, 512000)),
        (SCROLL, 1, (2, 2, 0, 0, 128000), (2, 1, 1, 1, 86400)),
        (SCROLL, 2, (2, 2, 0, 0, 512000), (2, 1, 1, 1, 324992)),
        (SEAM, 1, (2, 2, 0, 0, 128000), (2, 2, 0, 0, 128000)),
        (SEAM, 2, (2, 2, 0, 0, 512000), (2, 2, 0, 0, 512000)),
    ],
)
def test_measured_ocr_calls_crop_reads_and_input_pixels_are_reported(
    summary: RecognitionSummary,
    variant: str,
    scale: int,
    full: Counts,
    incremental: Counts,
) -> None:
    case = _case(summary, variant, scale)

    assert _counts(case.full) == full
    assert _counts(case.incremental) == incremental


def test_benchmark_covers_every_variant_at_every_scale(summary: RecognitionSummary) -> None:
    combinations = {(case.variant, case.scale) for case in summary.cases}

    assert combinations == {(variant, scale) for variant in VARIANTS for scale in SCALES}
    for case in summary.cases:
        assert (case.width, case.height) == (BASE_WIDTH * case.scale, BASE_HEIGHT * case.scale)


def test_unknown_frame_variant_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown recognition variant"):
        build_frames("unknown", 1)


def test_measured_counts_repeat_identically() -> None:
    assert run_benchmark() == run_benchmark()


def test_incremental_labels_match_full_reads_for_every_case(summary: RecognitionSummary) -> None:
    for case in summary.cases:
        _assert_labels_match(case.incremental.labels, case.full.labels)


def test_normalized_labels_are_identical_across_scales(summary: RecognitionSummary) -> None:
    for variant in VARIANTS:
        one_x = _case(summary, variant, 1)
        two_x = _case(summary, variant, 2)

        _assert_labels_match(one_x.incremental.labels, two_x.incremental.labels)


@pytest.mark.parametrize("scale", SCALES)
def test_identical_frames_reuse_the_cached_frame_without_reading_again(
    summary: RecognitionSummary,
    scale: int,
) -> None:
    case = _case(summary, IDENTICAL, scale)
    pixels = case.width * case.height

    assert case.incremental.ocr_calls == 1
    assert case.incremental.input_pixels == pixels
    assert case.full.ocr_calls == 3
    assert case.full.input_pixels == 3 * pixels


@pytest.mark.parametrize("scale", SCALES)
def test_localized_change_reads_a_smaller_cropped_region(summary: RecognitionSummary, scale: int) -> None:
    case = _case(summary, LOCALIZED, scale)
    texts = {text for text, _ in case.incremental.labels}

    assert case.incremental.full_reads == 1
    assert case.incremental.crop_reads == 1
    assert case.incremental.input_pixels < case.full.input_pixels
    assert "Rename" in texts and "Edit" not in texts


@pytest.mark.parametrize("scale", SCALES)
def test_remote_changes_fall_back_to_the_same_work_as_full_reads(
    summary: RecognitionSummary,
    scale: int,
) -> None:
    case = _case(summary, REMOTE, scale)
    texts = {text for text, _ in case.incremental.labels}

    assert _counts(case.incremental) == _counts(case.full)
    assert case.incremental.crop_attempts == 0
    assert {"New", "Cancel", "Retry"} <= texts


@pytest.mark.parametrize("scale", SCALES)
def test_scrolling_reads_a_padded_crop_and_keeps_fixed_labels(summary: RecognitionSummary, scale: int) -> None:
    case = _case(summary, SCROLL, scale)
    base_case = _case(summary, IDENTICAL, scale)
    base_boxes = dict(base_case.incremental.labels)
    shift = SCROLL_OFFSET / BASE_HEIGHT

    assert case.incremental.full_reads == 1
    assert case.incremental.crop_reads == 1
    assert case.incremental.input_pixels < case.full.input_pixels
    for text, box in case.incremental.labels:
        if text in ("Open", "Edit", "Paste"):
            assert box[1] == pytest.approx(base_boxes[text][1] + shift, abs=1e-9)
        else:
            assert box == pytest.approx(base_boxes[text], abs=1e-9)


@pytest.mark.parametrize("scale", SCALES)
def test_label_crossing_the_crop_seam_falls_back_to_a_full_read(
    summary: RecognitionSummary,
    scale: int,
) -> None:
    case = _case(summary, SEAM, scale)
    texts = {text for text, _ in case.incremental.labels}

    assert case.incremental.ocr_calls == 2
    assert case.incremental.full_reads == 2
    assert case.incremental.crop_reads == 0
    assert case.incremental.crop_attempts == 0
    assert case.incremental.input_pixels == case.full.input_pixels
    assert {"Redo", "Rename"} <= texts
    assert len(texts) == 10
