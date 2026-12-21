from PIL import Image

from runtime import screencache
from runtime.actions import Action
from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import record_revision
from runtime.picturescreen import Captured
from runtime.realtime.perception import LiveObservation
from runtime.snapshot import Element, Snapshot
from tests.support.perception import FakePixels, FakeScreen
from tests.support.revisions import PID, WINDOW, Streams


def test_a_key_without_a_reference_rejects_a_racing_dispatch_read() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    watch = cache.watch(PID)
    mark = watch.mark()
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": PID},
                        window=WINDOW, binding=Binding("window"))
    streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
    record_revision(snapshot, watch, start_mark=mark)
    observation = LiveObservation(FakeScreen(None), lambda: False, cache)

    assert not observation.is_current(Action("key", text="cmd+a"), snapshot)


def test_pixel_changes_advance_the_exact_window_without_invalidating_its_tree() -> None:
    cache = screencache.ScreenCache(make_observer=Streams())
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": PID},
                        window=WINDOW, binding=Binding("window"),
                        elements=[Element(1, "AXButton", "button", "Go", frame=[10.0, 10.0, 20.0, 20.0])])
    record_revision(snapshot, cache.watch(PID))
    cache.store(PID, snapshot)
    image = Image.new("RGB", (60, 60), "white")
    screen = FakeScreen(Captured(image, [0.0, 0.0, 60.0, 60.0], FakePixels(fitted=image), 7))
    observation = LiveObservation(screen, lambda: False, cache)
    try:
        assert observation.bind(snapshot)
        image.paste("black", (0, 0, 60, 60))
        assert not observation.is_current(Action("press", target=1), snapshot)
        assert cache.revisions(PID, WINDOW, "window").visual == 1
        assert cache.revisions(PID, WINDOW, "other").visual == 0
        assert cache.fresh(PID) is snapshot
    finally:
        observation.clear()
