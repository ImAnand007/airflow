from __future__ import annotations

import pytest

from benchmark.regions.fixtures import Change
from benchmark.regions.geometry import (
    Band,
    BoxedLabel,
    Label,
    ParityOutcome,
    evaluate_parity,
    merge_labels,
    translate_labels,
)
from benchmark.vision_scene import Scene

WIDTH = 200
HEIGHT = 100
FRAME = (-400.0, -300.0, float(WIDTH), float(HEIGHT))


def _make_scene(scale: int) -> Scene:
    return Scene(
        name=f"{scale}x",
        scale=scale,
        image=object(),
        frame=FRAME,
        image_width=WIDTH * scale,
        image_height=HEIGHT * scale,
        labels=(),
    )


def _make_boxed_label(text: str, center_x: float, center_y: float, width: float = 20.0,
                      height: float = 10.0) -> BoxedLabel:
    return BoxedLabel(text, (center_x - width / 2, center_y - height / 2, width, height))


def _change(kind: str, old_text: str, new_text: str | None) -> Change:
    return Change(index=0, kind=kind, old_text=old_text, new_text=new_text)


def _make_band() -> Band:
    return Band(
        left=-380.0,
        top=-290.0,
        width=100.0,
        height=50.0,
        pixels=(40, 20, 240, 120),
        scale=2,
    )


@pytest.mark.parametrize("scale", [1, 2])
def test_translate_labels_maps_fraction_boxes_from_crop_into_negative_origin_points(scale: int) -> None:
    scene = _make_scene(scale)
    band = Band(
        left=FRAME[0] + 20.0,
        top=FRAME[1] + 10.0,
        width=100.0,
        height=50.0,
        pixels=(20 * scale, 10 * scale, 120 * scale, 60 * scale),
        scale=scale,
    )
    raw: list[Label] = [("Send", [0.2, 0.3, 0.4, 0.1])]

    labels = translate_labels(raw, scene, band.crop_offset())

    assert labels == [BoxedLabel("Send", (-360.0, -275.0, 40.0, 5.0))]


def test_band_geometry_reports_point_frame_and_pixel_crop_offset() -> None:
    band = _make_band()

    assert band.point_frame() == [-380.0, -290.0, 100.0, 50.0]
    assert band.crop_offset() == (40.0, 20.0, 200.0, 100.0, 2)


def test_band_contains_uses_the_label_center_with_inclusive_edges() -> None:
    band = _make_band()

    assert band.contains(_make_boxed_label("Inside", -330.0, -260.0))
    assert band.contains(_make_boxed_label("Edge", -280.0, -240.0))
    assert not band.contains(_make_boxed_label("Outside", -270.0, -260.0))
    assert not band.contains(_make_boxed_label("Above", -330.0, -300.0))


def test_merge_labels_drops_previous_labels_centered_in_band_and_appends_region() -> None:
    band = _make_band()
    kept = _make_boxed_label("Outside", -100.0, -100.0)
    dropped = _make_boxed_label("Inside", -330.0, -260.0)
    replacement = _make_boxed_label("New", -330.0, -260.0)

    merged = merge_labels([kept, dropped], [replacement], band)

    assert merged == [kept, replacement]


def test_merge_labels_preserves_duplicate_text_outside_band() -> None:
    band = _make_band()
    outside_duplicate = _make_boxed_label("Save", -100.0, -100.0)
    band_old = _make_boxed_label("Save", -330.0, -260.0)

    merged = merge_labels([outside_duplicate, band_old], [], band)

    assert merged == [outside_duplicate]


def test_parity_accepts_duplicate_text_matched_one_to_one_by_center() -> None:
    whole = [_make_boxed_label("Save", -100.0, -100.0), _make_boxed_label("Save", -100.0, -50.0)]
    incremental = [_make_boxed_label("Save", -100.0, -50.0), _make_boxed_label("Save", -100.0, -100.0)]
    change = _change("old", "Save", "Save")

    outcome: ParityOutcome = evaluate_parity(whole, incremental, change)

    assert outcome.has_text_parity
    assert outcome.has_position_parity
    assert (outcome.missing_labels, outcome.stale_labels, outcome.mispositioned_labels) == (0, 0, 0)
    assert outcome.old_text_retained == 0
    assert outcome.max_center_error_points == 0.0


@pytest.mark.parametrize(
    ("whole", "incremental", "expected_center_error"),
    [
        (
            [_make_boxed_label("Save", -100.0, -100.0), _make_boxed_label("Save", -80.0, -100.0)],
            [_make_boxed_label("Save", -90.0, -100.0), _make_boxed_label("Save", -110.0, -100.0)],
            10.0,
        ),
        (
            [_make_boxed_label("Save", -100.0, -100.0), _make_boxed_label("Save", -90.0, -100.0)],
            [_make_boxed_label("Save", -96.0, -100.0), _make_boxed_label("Save", 0.0, -100.0)],
            90.0,
        ),
    ],
)
def test_parity_is_order_invariant_for_ambiguous_duplicate_centers(
    whole: list[BoxedLabel],
    incremental: list[BoxedLabel],
    expected_center_error: float,
) -> None:
    change = _change("old", "Save", "Save")

    forward = evaluate_parity(whole, incremental, change)
    reversed_outcome = evaluate_parity(list(reversed(whole)), list(reversed(incremental)), change)

    assert forward == reversed_outcome
    assert forward.mispositioned_labels == 2
    assert forward.max_center_error_points == expected_center_error


def test_parity_counts_duplicate_multiplicity_differences_as_missing_or_stale() -> None:
    two_copies = [_make_boxed_label("Save", -100.0, -100.0), _make_boxed_label("Save", -100.0, -50.0)]
    one_copy = [_make_boxed_label("Save", -100.0, -50.0)]
    change = _change("delete", "Save", None)

    missing_outcome = evaluate_parity(two_copies, one_copy, change)
    stale_outcome = evaluate_parity(one_copy, two_copies, change)

    assert (missing_outcome.missing_labels, missing_outcome.stale_labels) == (1, 0)
    assert not missing_outcome.has_text_parity
    assert (stale_outcome.missing_labels, stale_outcome.stale_labels) == (0, 1)
    assert not stale_outcome.has_text_parity


def test_parity_flags_deleted_old_text_still_present_in_incremental() -> None:
    whole = [_make_boxed_label("Send", -100.0, -100.0)]
    incremental = [_make_boxed_label("Send", -100.0, -100.0), _make_boxed_label("Save", -330.0, -260.0)]
    change = _change("delete", "Save", None)

    outcome = evaluate_parity(whole, incremental, change)

    assert outcome.stale_labels == 1
    assert outcome.old_text_retained == 1
    assert not outcome.has_text_parity


def test_parity_flags_stale_incremental_label_not_in_whole() -> None:
    whole = [_make_boxed_label("Send", -100.0, -100.0)]
    incremental = [_make_boxed_label("Send", -100.0, -100.0), _make_boxed_label("Ghost", -100.0, -50.0)]
    change = _change("old", "Save", "Save")

    outcome = evaluate_parity(whole, incremental, change)

    assert outcome.stale_labels == 1
    assert outcome.missing_labels == 0
    assert outcome.old_text_retained == 0
    assert not outcome.has_text_parity
    assert outcome.has_position_parity


def test_parity_flags_shifted_label_beyond_center_tolerance() -> None:
    whole = [_make_boxed_label("Send", -100.0, -100.0)]
    incremental = [_make_boxed_label("Send", -100.0, -96.0)]
    change = _change("old", "Save", "Save")

    outcome = evaluate_parity(whole, incremental, change)

    assert outcome.mispositioned_labels == 1
    assert outcome.has_text_parity
    assert not outcome.has_position_parity
    assert outcome.max_center_error_points == 4.0


def test_parity_accepts_center_error_at_tolerance_boundary() -> None:
    whole = [_make_boxed_label("Send", -100.0, -100.0)]
    incremental = [_make_boxed_label("Send", -100.0, -97.0)]
    change = _change("old", "Save", "Save")

    outcome = evaluate_parity(whole, incremental, change)

    assert outcome.has_position_parity
    assert outcome.max_center_error_points == 3.0


def test_parity_rejects_missing_and_shifted_labels_against_whole() -> None:
    whole = [_make_boxed_label("Send", -100.0, -100.0), _make_boxed_label("Save", -100.0, -50.0)]
    incremental = [_make_boxed_label("Save", -100.0, -40.0)]
    change = _change("old", "Send", "Enviar")

    outcome = evaluate_parity(whole, incremental, change)

    assert (outcome.missing_labels, outcome.stale_labels, outcome.mispositioned_labels) == (1, 0, 1)
    assert not outcome.has_text_parity
    assert not outcome.has_position_parity
    assert outcome.max_center_error_points == 10.0
    assert outcome.old_text_retained == 0


def test_parity_does_not_count_old_text_preserved_outside_band_as_retained() -> None:
    outside_duplicate = _make_boxed_label("Save", -100.0, -100.0)
    changed_label = _make_boxed_label("New", -330.0, -260.0)
    labels = [outside_duplicate, changed_label]
    change = _change("old", "Save", "New")

    outcome = evaluate_parity(labels, labels, change)

    assert outcome.old_text_retained == 0
    assert outcome.has_text_parity
    assert outcome.has_position_parity


def test_parity_counts_only_excess_old_text_duplicates_over_whole() -> None:
    outside_duplicate = _make_boxed_label("Save", -100.0, -100.0)
    stale_old = _make_boxed_label("Save", -330.0, -260.0)
    whole = [outside_duplicate]
    incremental = [outside_duplicate, stale_old]
    change = _change("delete", "Save", None)

    outcome = evaluate_parity(whole, incremental, change)

    assert outcome.old_text_retained == 1
    assert outcome.stale_labels == 1
