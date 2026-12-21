from __future__ import annotations

import pytest

from runtime.axtree import Element, Snapshot
from runtime.desktopstate import (
    DesktopEvent,
    DesktopState,
    NotificationMetadata,
    ObservedNotification,
    RevisionKind,
    StructuralRevision,
    classify_notification,
)
from runtime.desktopstate.schema import STRUCTURAL_KINDS


def snapshot(
    window: str = "Notes",
    label: str = "Done",
    frame: list[float] | None = None,
    selected: bool = False,
    focused: bool = False,
    dialog: str = "",
    pid: int = 1,
) -> Snapshot:
    element = Element(
        id=1,
        role="AXButton",
        kind="button",
        label=label,
        frame=list(frame or [10.0, 20.0, 80.0, 30.0]),
        selected=selected,
        focused=focused,
    )
    return Snapshot(app={"pid": pid, "bundle_id": "org.example.app"}, window=window, elements=[element], dialog=dialog)


def test_each_revision_kind_is_independent_and_monotonic() -> None:
    state = DesktopState()
    before = state.revisions(1, "Notes")

    assert before.structural() == (0, 0, 0, 0, 0)
    assert before.visual == 0

    for kind in RevisionKind:
        state.record(DesktopEvent(1, kind, window="Notes"))

    after = state.revisions(1, "Notes")
    assert after == before.bumped(RevisionKind.FOCUS).bumped(RevisionKind.WINDOW) \
        .bumped(RevisionKind.GEOMETRY).bumped(RevisionKind.CONTENT) \
        .bumped(RevisionKind.DIALOG).bumped(RevisionKind.VISUAL)

    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="Notes"))
    repeated = state.revisions(1, "Notes")
    assert repeated.content == after.content + 1
    assert repeated.focus == after.focus
    assert repeated.geometry == after.geometry and repeated.visual == after.visual


def test_targets_for_one_process_and_between_processes_are_independent() -> None:
    state = DesktopState()

    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="Notes"))
    state.record(DesktopEvent(1, RevisionKind.GEOMETRY, window="Other"))
    state.record(DesktopEvent(2, RevisionKind.CONTENT, window="Notes"))

    notes = state.revisions(1, "Notes")
    other = state.revisions(1, "Other")
    second_process = state.revisions(2, "Notes")

    assert (notes.content, notes.geometry) == (1, 0)
    assert (other.content, other.geometry) == (0, 1)
    assert (second_process.content, second_process.geometry) == (1, 0)


def test_process_revisions_apply_to_every_window_of_that_process_only() -> None:
    state = DesktopState()
    state.record(DesktopEvent(1, RevisionKind.CONTENT))
    state.record(DesktopEvent(2, RevisionKind.CONTENT))

    assert state.revisions(1, "Notes").content == 1
    assert state.revisions(1, None).content == 1
    assert state.revisions(2, "Notes").content == 1


@pytest.mark.parametrize(
    ("notification", "metadata", "expected"),
    [
        ("AXFocusedUIElementChanged", NotificationMetadata(window="Notes"), RevisionKind.FOCUS),
        ("AXWindowResized", NotificationMetadata(window="Notes"), RevisionKind.GEOMETRY),
        ("AXWindowMoved", NotificationMetadata(window="Notes"), RevisionKind.GEOMETRY),
        ("AXSelectedRowsChanged", NotificationMetadata(window="Notes"), RevisionKind.CONTENT),
        ("AXSelectedTextChanged", NotificationMetadata(window="Notes"), RevisionKind.CONTENT),
        ("AXSheetCreated", NotificationMetadata(window="Notes"), RevisionKind.DIALOG),
        ("AXUIElementDestroyed", NotificationMetadata(role="AXSheet", window="Notes"), RevisionKind.DIALOG),
        ("AXValueChanged", NotificationMetadata(role="AXProgressIndicator", window="Notes"), RevisionKind.VISUAL),
        ("AXValueChanged", NotificationMetadata(window="Notes"), RevisionKind.CONTENT),
        ("AXUnknownNotification", NotificationMetadata(window="Notes"), RevisionKind.CONTENT),
    ],
)
def test_notifications_map_to_their_revision_kind(notification, metadata, expected) -> None:
    assert classify_notification(notification, metadata) is expected


def test_a_visual_animation_event_bumps_only_the_visual_revision() -> None:
    state = DesktopState()

    event = state.record_notification(
        1,
        "AXValueChanged",
        NotificationMetadata(role="AXProgressIndicator", window="Notes"),
    )

    revisions = state.revisions(1, "Notes")
    assert event is not None and event.kind is RevisionKind.VISUAL
    assert revisions.visual == 1
    assert revisions.structural() == (0, 0, 0, 0, 0)
    assert state.revisions(1, "Other").visual == 0


def test_window_and_dialog_events_invalidate_every_window_of_the_process() -> None:
    state = DesktopState()

    state.record_notification(1, "AXTitleChanged", NotificationMetadata(window="Notes"))
    state.record_notification(1, "AXSheetCreated", NotificationMetadata(window="Notes"))

    for window in ("Notes", "Other"):
        revisions = state.revisions(1, window)
        assert revisions.window == 1
        assert revisions.dialog == 1


def test_notifications_keep_provenance_metadata_without_raw_content() -> None:
    state = DesktopState()
    observed = ObservedNotification(1, "AXSheetCreated", 12.5, NotificationMetadata(role="AXSheet", window="Notes"))
    recorded = state.record_notification(1, observed.name, observed.metadata, at=observed.at)

    assert recorded is not None and recorded.notification == "AXSheetCreated"
    assert recorded.window is None and recorded.at == 12.5


def test_observed_snapshot_changes_bump_only_the_affected_revisions() -> None:
    state = DesktopState()
    base = snapshot()
    assert state.observe_snapshot(base) == ()
    assert state.observe_snapshot(snapshot()) == ()
    assert state.revisions(1, "Notes").structural() == (0, 0, 0, 0, 0)

    resized = snapshot(frame=[10.0, 20.0, 160.0, 60.0])
    assert state.observe_snapshot(resized) == (RevisionKind.GEOMETRY,)
    selected = snapshot(frame=[10.0, 20.0, 160.0, 60.0], selected=True)
    assert state.observe_snapshot(selected) == (RevisionKind.CONTENT,)
    focused = snapshot(frame=[10.0, 20.0, 160.0, 60.0], selected=True, focused=True)
    assert state.observe_snapshot(focused) == (RevisionKind.FOCUS,)
    dialog = snapshot(frame=[10.0, 20.0, 160.0, 60.0], selected=True, focused=True, dialog="sheet")
    assert state.observe_snapshot(dialog) == (RevisionKind.DIALOG,)

    renamed = snapshot(
        window="Other",
        frame=[10.0, 20.0, 160.0, 60.0],
        selected=True,
        focused=True,
        dialog="sheet",
    )
    assert state.observe_snapshot(renamed) == (RevisionKind.WINDOW,)
    assert state.observe_snapshot(renamed) == ()
    assert state.revisions(1, "Notes").window == 1
    assert state.revisions(1, "Other").window == 1


def test_observed_changes_in_another_window_do_not_touch_this_windows_content() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot(window="Notes"))
    state.observe_snapshot(snapshot(window="Other"))

    state.observe_snapshot(snapshot(window="Other", frame=[0.0, 0.0, 200.0, 100.0]))

    notes = state.revisions(1, "Notes")
    other = state.revisions(1, "Other")
    assert (notes.focus, notes.geometry, notes.content, notes.dialog) == (0, 0, 0, 0)
    assert (other.focus, other.geometry, other.content, other.dialog) == (0, 1, 0, 0)


def test_transient_dialog_open_and_close_keeps_stale_evidence_stale() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot())
    before = state.capture_structural(1, "Notes")

    state.record_notification(1, "AXSheetCreated", NotificationMetadata(window="Notes"))
    state.record_notification(
        1,
        "AXUIElementDestroyed",
        NotificationMetadata(role="AXSheet", window="Notes"),
    )
    assert state.revisions(1, "Notes").dialog == 2
    assert not before.still_matches(state)
    delta = state.delta_since(before)
    assert delta.changed == (RevisionKind.DIALOG,)
    assert delta.is_stale and not delta.unchanged

    state.record_notification(1, "AXSheetCreated", NotificationMetadata(window="Notes"))
    state.record_notification(1, "AXUIElementDestroyed")
    assert state.revisions(1, "Notes").dialog == 4


def test_transient_focus_change_keeps_stale_evidence_stale() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot())
    before = state.capture_structural(1, "Notes")
    for _ in range(2):
        state.record_notification(1, "AXFocusedUIElementChanged", NotificationMetadata(window="Notes"))

    assert not before.still_matches(state)
    assert state.delta_since(before).has(RevisionKind.FOCUS)


def test_visual_changes_do_not_make_a_structural_capture_stale() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot())
    before = state.capture_structural(1, "Notes")

    state.record(DesktopEvent(1, RevisionKind.VISUAL, window="Notes"))

    assert before.still_matches(state)
    assert state.delta_since(before).unchanged
    assert state.visual_revision(1, "Notes") == 1


def test_loss_and_reconnect_invalidate_earlier_structural_evidence() -> None:
    state = DesktopState()
    before = state.capture_structural(1, "Notes")
    state.record_connection(1, False)
    assert set(state.delta_since(before).changed) == set(STRUCTURAL_KINDS)

    state.record_connection(1, True)
    assert state.capture_structural(1, "Notes").still_matches(state)
    assert not before.still_matches(state)


def test_compare_structural_ignores_visual_and_requires_the_same_target_epochs() -> None:
    state = DesktopState()
    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="Notes"))
    before = state.capture_structural(1, "Notes")
    state.record(DesktopEvent(1, RevisionKind.GEOMETRY, window="Notes"))
    after = state.capture_structural(1, "Notes")

    delta = state.compare_structural(before, after)

    assert delta.changed == (RevisionKind.GEOMETRY,)
    assert not before.still_matches(DesktopState())
    assert state.compare_structural(after, before).has(RevisionKind.GEOMETRY)
    assert isinstance(after, StructuralRevision)


def test_state_eviction_is_bounded_and_evicted_identity_never_matches_again() -> None:
    state = DesktopState(max_processes=2, max_windows_per_process=2)
    token = state.capture_structural(1, "Notes")
    for pid in (1, 2, 3):
        state.record(DesktopEvent(pid, RevisionKind.CONTENT))
    assert state.occupancy[0] == 2
    for window in ("A", "B", "C"):
        state.record(DesktopEvent(3, RevisionKind.CONTENT, window=window))
    assert state.occupancy[1] <= 2
    state.record(DesktopEvent(1, RevisionKind.CONTENT))
    assert not token.still_matches(state)


def test_forgetting_a_target_keeps_old_tokens_stale() -> None:
    state = DesktopState()
    token = state.capture_structural(1, "Notes")
    state.record(DesktopEvent(1, RevisionKind.CONTENT, window="Notes"))
    state.forget(1)

    assert state.revisions(1, "Notes").structural() == (0, 0, 0, 0, 0)
    assert not token.still_matches(state)


@pytest.mark.parametrize(
    "arguments",
    [
        {"pid": 0, "kind": RevisionKind.CONTENT},
        {"pid": True, "kind": RevisionKind.CONTENT},
        {"pid": 1, "kind": "content"},
        {"pid": 1, "kind": RevisionKind.CONTENT, "window": 7},
        {"pid": 1, "kind": RevisionKind.CONTENT, "at": float("nan")},
    ],
)
def test_malformed_events_are_rejected(arguments: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        DesktopEvent(**arguments)


def test_record_notification_ignores_malformed_identity() -> None:
    state = DesktopState()

    assert state.record_notification(0, "AXValueChanged") is None
    assert state.record_notification(True, "AXValueChanged") is None
    assert state.record_notification(1, "AXValueChanged", NotificationMetadata(window="  Notes  ")) is not None
    assert state.revisions(1, "Notes").content == 1
