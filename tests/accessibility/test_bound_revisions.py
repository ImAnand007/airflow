from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import StructuralGuard, mark_before_read, record_read
from runtime.screencache import ScreenCache
from runtime.snapshot import Snapshot
from tests.support.revisions import PID, WINDOW, Streams


def capture(cache: ScreenCache, value: str = "initial") -> StructuralGuard:
    mark = mark_before_read(cache, PID)
    snapshot = Snapshot(app={"pid": PID}, window=WINDOW, binding=Binding("primary"), texts=[value])
    record_read(snapshot, mark)
    guard = StructuralGuard()
    guard.arm(snapshot, cache)

    return guard


def test_read_observing_new_content_supersedes_only_the_earlier_baseline() -> None:
    cache = ScreenCache(make_observer=Streams())
    previous = capture(cache)
    current = capture(cache, "changed")

    assert not previous.is_current()
    assert current.is_current()


def test_equal_titles_do_not_merge_events_for_distinct_bound_windows() -> None:
    streams = Streams()
    cache = ScreenCache(make_observer=streams)
    guard = capture(cache)

    streams.latest().emit("AXValueChanged", NotificationMetadata(window=WINDOW, window_id="secondary"))
    assert guard.is_current()

    streams.latest().emit("AXValueChanged", NotificationMetadata(window=WINDOW, window_id="primary"))
    assert not guard.is_current()


def test_a_reconnect_during_capture_cannot_reuse_the_old_notification_count() -> None:
    cache = ScreenCache(make_observer=Streams())
    mark = mark_before_read(cache, PID)
    cache.watch(PID).stop()
    cache.watch(PID).mark()
    snapshot = Snapshot(app={"pid": PID}, window=WINDOW, binding=Binding("primary"))
    record_read(snapshot, mark)
    guard = StructuralGuard()
    guard.arm(snapshot, cache)

    assert not guard.is_current()
    assert capture(cache).is_current()


def test_an_app_change_during_a_read_does_not_transfer_revision_evidence() -> None:
    cache = ScreenCache(make_observer=Streams())
    mark = mark_before_read(cache, PID)
    snapshot = Snapshot(app={"pid": PID + 1}, window=WINDOW, binding=Binding("primary"))
    record_read(snapshot, mark)
    guard = StructuralGuard()
    guard.arm(snapshot, cache)

    assert not guard.is_current()
