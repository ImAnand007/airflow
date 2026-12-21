from __future__ import annotations

from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.desktopstate import DesktopState, NotificationMetadata, RevisionKind
from runtime.desktopstate.schema import WindowKey


def snapshot(window: str = "Notes", label: str = "Done", frame: list[float] | None = None,
             selected: bool = False, focused: bool = False, dialog: str = "", pid: int = 1) -> Snapshot:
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


def windowed(window: str, handle: str, label: str = "Done") -> Snapshot:
    made = snapshot(window=window, label=label)
    made.binding = Binding(window=handle)
    return made


def test_same_title_windows_with_exact_ids_keep_independent_observations() -> None:
    state = DesktopState()
    first = windowed("Same", "w1", label="A")
    second = windowed("Same", "w2", label="B")

    assert state.observe_snapshot(first) == ()
    assert state.observe_snapshot(second) == (RevisionKind.WINDOW,)
    assert state.observe_snapshot(second) == ()


def test_same_title_windows_with_exact_ids_keep_independent_content_revisions() -> None:
    state = DesktopState()
    state.observe_snapshot(windowed("Same", "w1"))
    state.observe_snapshot(windowed("Same", "w2"))

    state.record_notification(
        1, "AXValueChanged", NotificationMetadata(window="Same", window_id="w1")
    )

    assert state.revisions(1, "Same", window_id="w1").content == 1
    assert state.revisions(1, "Same", window_id="w2").content == 0


def test_visual_event_for_an_unseen_window_does_not_create_or_evict_targets() -> None:
    state = DesktopState(max_windows_per_process=1)
    state.observe_snapshot(snapshot(window="Notes"))
    occupancy = state.occupancy
    notes = state.capture_structural(1, "Notes")
    unseen = state.capture_structural(1, "Unseen")

    state.record_notification(
        1, "AXValueChanged", NotificationMetadata(role="AXProgressIndicator", window="Unseen")
    )

    assert state.occupancy == occupancy
    assert notes.still_matches(state)
    assert unseen.still_matches(state)
    assert state.revisions(1, "Unseen").visual == 1
    assert state.revisions(1, "Notes").visual == 0


def test_visual_event_for_an_unseen_process_does_not_add_an_entry() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot(window="Notes"))

    state.record_visual(2, "Animation")

    assert state.occupancy == (1, 1)
    assert state.revisions(2, "Animation").visual == 1


def test_content_event_with_a_raw_title_during_a_read_marks_the_read_stale() -> None:
    state = DesktopState()
    clean = windowed("Notes", "w1")
    state.observe_snapshot(clean)
    since = state.revisions(1, WindowKey("Notes", "w1"))

    state.record_notification(
        1, "AXValueChanged", NotificationMetadata(window="Notes - raw", window_id="w1")
    )
    _, stale = state.observe_read(clean, 1, WindowKey("Notes", "w1"), since)

    assert stale is True


def test_visual_event_with_a_different_title_spelling_keeps_the_structural_token_valid() -> None:
    state = DesktopState()
    state.observe_snapshot(windowed("Notes", "w1"))
    before = state.capture_structural(1, "Notes", window_id="w1")

    event = state.record_notification(
        1, "AXValueChanged",
        NotificationMetadata(role="AXProgressIndicator", window="Notes - raw", window_id="w1"),
    )

    assert event is not None and event.kind is RevisionKind.VISUAL
    assert before.still_matches(state)
    assert state.visual_revision(1, "Notes", window_id="w1") == 1


def test_record_visual_with_a_different_title_spelling_keeps_the_structural_token_valid() -> None:
    state = DesktopState()
    state.observe_snapshot(windowed("Notes", "w1"))
    before = state.capture_structural(1, "Notes", window_id="w1")

    state.record_visual(1, "Notes - raw", window_id="w1")

    assert before.still_matches(state)
    assert state.visual_revision(1, "Notes", window_id="w1") == 1


def test_destroyed_ordinary_control_while_a_dialog_is_open_stays_a_content_change() -> None:
    state = DesktopState()
    state.observe_snapshot(snapshot(window="Notes"))
    state.record_notification(1, "AXSheetCreated", NotificationMetadata(window="Notes"))
    dialog = state.revisions(1, "Notes").dialog

    state.record_notification(
        1, "AXUIElementDestroyed", NotificationMetadata(role="AXButton", window="Notes")
    )

    assert state.revisions(1, "Notes").dialog == dialog
    assert state.revisions(1, "Notes").content == 1
    assert state.revisions(1, "Other").dialog == dialog
    assert state.revisions(1, "Other").content == 0


def test_a_visual_event_before_the_first_read_survives_an_exact_window_rename() -> None:
    state = DesktopState()
    state.record_visual(1, "Initial title", window_id="w1")
    state.observe_snapshot(windowed("New title", "w1"))
    assert state.visual_revision(1, "New title", window_id="w1") == 1
    state.record_visual(1, "New title", window_id="w1")
    assert state.visual_revision(1, "New title", window_id="w1") == 2
    assert state.revisions(1, "New title").visual == 2


def test_read_without_a_handle_catches_a_raw_window_title_during_capture() -> None:
    state = DesktopState()
    before = snapshot(window="Notes Draft")
    key = WindowKey(before.window)
    since = state.revisions(1, key)
    state.record_notification(1, "AXValueChanged", NotificationMetadata(window="Notes\n  Draft", window_id="w1"))
    _, stale = state.observe_read(before, 1, key, since)
    assert stale
