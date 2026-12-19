from __future__ import annotations

from dataclasses import replace

import pytest

from benchmark.region_stream import (
    CHANGE_ADDED,
    CHANGE_MOVED,
    CHANGE_REMOVED,
    LabelChange,
    RegionObservation,
    RegionStream,
    WindowContext,
)
from benchmark.regions.geometry import Band, BoxedLabel

WIDTH = 200.0
HEIGHT = 100.0
BASE_CONTEXT = WindowContext(
    window_id="window",
    document_id="document",
    scale=2,
    width_in_points=WIDTH,
    height_in_points=HEIGHT,
)
CHANGED_CONTEXTS = (
    replace(BASE_CONTEXT, document_id="other-document"),
    replace(BASE_CONTEXT, scale=1),
    replace(BASE_CONTEXT, width_in_points=300.0),
    replace(BASE_CONTEXT, height_in_points=80.0),
)


def _label(text: str, center_x: float, center_y: float) -> BoxedLabel:
    return BoxedLabel(text, (center_x - 5.0, center_y - 2.5, 10.0, 5.0))


def _band() -> Band:
    return Band(
        left=20.0,
        top=20.0,
        width=60.0,
        height=40.0,
        pixels=(40, 40, 160, 120),
        scale=2,
    )


def _observation(sequence: int, labels: tuple[BoxedLabel, ...], region: Band | None = None) -> RegionObservation:
    return RegionObservation(BASE_CONTEXT, sequence=sequence, labels=labels, region=region)


def test_first_observation_emits_added_labels_and_retains_them() -> None:
    stream = RegionStream()
    title = _label("Title", 100.0, 10.0)

    update = stream.apply(_observation(0, (title,)))

    assert update.is_stale is False
    assert update.is_invalidated is False
    assert update.labels == (title,)
    assert update.changes == (LabelChange(CHANGE_ADDED, title),)
    assert stream.visible_labels == (title,)


def test_region_observation_drops_disappeared_label_and_keeps_outside_labels() -> None:
    stream = RegionStream()
    outside = _label("Outside", 150.0, 50.0)
    inside = _label("Inside", 45.0, 40.0)
    stream.apply(_observation(0, (outside, inside)))

    update = stream.apply(_observation(1, (), region=_band()))

    assert update.labels == (outside,)
    assert update.changes == (LabelChange(CHANGE_REMOVED, inside),)


def test_moved_label_inside_region_emits_one_move_with_previous_position() -> None:
    stream = RegionStream()
    old_position = _label("Send", 35.0, 35.0)
    new_position = _label("Send", 65.0, 50.0)
    stream.apply(_observation(0, (old_position,), region=_band()))

    update = stream.apply(_observation(1, (new_position,), region=_band()))

    assert update.labels == (new_position,)
    assert update.changes == (LabelChange(CHANGE_MOVED, new_position, old_position),)


def test_older_or_repeated_sequence_is_stale_and_does_not_replace_labels() -> None:
    stream = RegionStream()
    current = _label("Current", 100.0, 20.0)
    old = _label("Old", 100.0, 20.0)
    replacement = _label("Replacement", 100.0, 20.0)
    stream.apply(_observation(4, (current,)))

    older_update = stream.apply(_observation(3, (old,)))
    repeated_update = stream.apply(_observation(4, (old,)))

    assert older_update.is_stale
    assert repeated_update.is_stale
    assert older_update.labels == (current,)
    assert repeated_update.labels == (current,)
    assert older_update.changes == ()
    assert repeated_update.changes == ()

    newer_update = stream.apply(_observation(5, (replacement,)))

    assert newer_update.is_stale is False
    assert newer_update.labels == (replacement,)
    assert newer_update.changes == (
        LabelChange(CHANGE_REMOVED, current),
        LabelChange(CHANGE_ADDED, replacement),
    )


@pytest.mark.parametrize("context", CHANGED_CONTEXTS)
def test_context_change_invalidates_all_labels_even_when_text_and_frame_match(context: WindowContext) -> None:
    stream = RegionStream()
    label = _label("Title", 100.0, 20.0)
    stream.apply(_observation(0, (label,)))

    update = stream.apply(
        RegionObservation(context, sequence=1, labels=(label,)),
    )

    assert update.is_invalidated
    assert update.labels == (label,)
    assert update.changes == (
        LabelChange(CHANGE_REMOVED, label),
        LabelChange(CHANGE_ADDED, label),
    )


@pytest.mark.parametrize("context", CHANGED_CONTEXTS)
def test_stale_sequence_is_rejected_even_when_context_changes(context: WindowContext) -> None:
    stream = RegionStream()
    current = _label("Current", 100.0, 20.0)
    stream.apply(_observation(4, (current,)))

    update = stream.apply(RegionObservation(context, sequence=4, labels=(_label("Old", 100.0, 20.0),)))

    assert update.is_stale and update.is_invalidated is False
    assert update.labels == stream.labels_for("window") == (current,) and update.changes == ()


def test_privacy_change_invalidates_labels_and_never_emits_private_text() -> None:
    stream = RegionStream()
    public = _label("Inbox", 100.0, 20.0)
    secret = _label("Secret", 100.0, 20.0)
    stream.apply(_observation(0, (public,)))

    private_context = replace(BASE_CONTEXT, is_private=True)
    private_update = stream.apply(
        RegionObservation(private_context, sequence=1, labels=(secret,)),
    )

    assert private_update.is_invalidated
    assert private_update.labels == ()
    assert private_update.changes == (LabelChange(CHANGE_REMOVED, public),)
    assert stream.visible_labels == ()
    assert stream.labels_for("window") == ()

    public_update = stream.apply(_observation(2, (secret,)))

    assert public_update.is_invalidated
    assert public_update.labels == (secret,)
    assert public_update.changes == (LabelChange(CHANGE_ADDED, secret),)


def test_window_switch_invalidates_the_previous_window_and_clears_its_labels() -> None:
    stream = RegionStream()
    first_label = _label("First", 100.0, 20.0)
    second_label = _label("Second", 100.0, 20.0)
    stream.apply(_observation(0, (first_label,)))
    other_context = replace(BASE_CONTEXT, window_id="other-window")

    switch_update = stream.apply(
        RegionObservation(other_context, sequence=0, labels=(second_label,)),
    )

    assert switch_update.is_invalidated
    assert switch_update.labels == (second_label,)
    assert switch_update.changes == (
        LabelChange(CHANGE_REMOVED, first_label),
        LabelChange(CHANGE_ADDED, second_label),
    )
    assert stream.labels_for("window") == ()
    assert stream.visible_labels == (second_label,)

    return_update = stream.apply(_observation(1, (first_label,)))

    assert return_update.is_invalidated
    assert return_update.labels == (first_label,)
    assert return_update.changes == (
        LabelChange(CHANGE_REMOVED, second_label),
        LabelChange(CHANGE_ADDED, first_label),
    )


def test_whole_frame_observation_replaces_all_labels() -> None:
    stream = RegionStream()
    first = _label("First", 100.0, 20.0)
    second = _label("Second", 100.0, 60.0)
    stream.apply(_observation(0, (first,)))

    update = stream.apply(_observation(1, (second,)))

    assert update.labels == (second,)
    assert update.changes == (
        LabelChange(CHANGE_REMOVED, first),
        LabelChange(CHANGE_ADDED, second),
    )


def test_label_retention_is_bounded_per_window() -> None:
    stream = RegionStream(max_labels_per_window=2)
    labels = (
        _label("First", 30.0, 20.0),
        _label("Second", 60.0, 20.0),
        _label("Third", 90.0, 20.0),
    )

    update = stream.apply(_observation(0, labels))

    assert update.labels == labels[:2]
    assert update.changes == tuple(LabelChange(CHANGE_ADDED, label) for label in labels[:2])
    assert len(stream.visible_labels) == 2


@pytest.mark.parametrize(
    ("max_labels", "expected"),
    [(4, ("Outside", "OutsideTwo", "NewOne", "NewTwo")), (3, ("Outside", "NewOne", "NewTwo"))],
)
def test_band_labels_keep_order_and_prioritize_new_labels(max_labels: int, expected: tuple[str, ...]) -> None:
    stream = RegionStream(max_labels_per_window=max_labels)
    outside = (_label("Outside", 150.0, 50.0), _label("OutsideTwo", 170.0, 50.0))
    stream.apply(_observation(0, outside + (_label("OldInside", 45.0, 40.0),)))
    incoming = (_label("NewOne", 40.0, 40.0), _label("NewTwo", 60.0, 50.0))

    update = stream.apply(_observation(1, incoming, region=_band()))

    assert tuple(label.text for label in update.labels) == expected


def test_tracked_windows_are_bounded_by_least_recent_use() -> None:
    stream = RegionStream(max_windows=2)
    for window_id in ("one", "two", "three"):
        context = replace(BASE_CONTEXT, window_id=window_id)
        label = _label(window_id, 100.0, 20.0)
        stream.apply(RegionObservation(context, sequence=0, labels=(label,)))

    assert stream.tracked_window_count == 2
    assert stream.labels_for("one") == ()
    assert stream.labels_for("three") != ()


def test_rejected_stale_observation_does_not_promote_window_in_lru_order() -> None:
    stream = RegionStream(max_windows=2)
    for window_id in ("one", "two"):
        context = replace(BASE_CONTEXT, window_id=window_id)
        stream.apply(RegionObservation(context, sequence=1, labels=(_label(window_id, 100.0, 20.0),)))

    stale = RegionObservation(replace(BASE_CONTEXT, window_id="one"), 1, (_label("Stale", 100.0, 20.0),))
    assert stream.apply(stale).is_stale
    stream.apply(RegionObservation(replace(BASE_CONTEXT, window_id="three"), 0, (_label("three", 100.0, 20.0),)))

    assert stream.tracked_window_count == 2 and stream.labels_for("three") != ()
    assert stream.labels_for("one") == ()


def test_stream_rejects_negative_observation_sequence() -> None:
    stream = RegionStream()

    with pytest.raises(ValueError, match="sequence"):
        stream.apply(_observation(-1, ()))


@pytest.mark.parametrize("context", [
    replace(BASE_CONTEXT, window_id=""),
    replace(BASE_CONTEXT, scale=0),
    replace(BASE_CONTEXT, width_in_points=0.0),
    replace(BASE_CONTEXT, height_in_points=-1.0),
])
def test_stream_rejects_invalid_window_context(context: WindowContext) -> None:
    stream = RegionStream()

    with pytest.raises(ValueError):
        stream.apply(RegionObservation(context, sequence=0, labels=()))


def test_stream_rejects_zero_window_bound() -> None:
    with pytest.raises(ValueError):
        RegionStream(max_windows=0)


def test_stream_rejects_zero_label_bound() -> None:
    with pytest.raises(ValueError):
        RegionStream(max_labels_per_window=0)
