"""The drag action: the checks the executor makes and the gesture it asks runtime.keys for.

Every test uses fakes: the pointer gesture, the Accessibility reads and the scroller are
replaced, so no drag and no window of this Mac is ever touched.
"""
import pytest

from runtime import keys, pointwords
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, DRY, FAILED, REFUSED, STALE, STOPPED, Executor
from runtime.safety import AllowAll, DenyAll


class FakeAX:
    """The slice of the Accessibility layer the executor reads: live role/label/frame."""

    AS = None

    def __init__(self, by_handle=None):
        self.by_handle = by_handle or {}

    def attrs(self, handle, names):
        return dict(self.by_handle.get(handle, {}))


class FakeReader:
    def __init__(self, by_handle=None):
        self.ax = FakeAX(by_handle)


def element(i, label, frame=(100.0, 100.0, 40.0, 20.0), handle=None, **kw):
    return Element(id=i, role=kw.pop("role", "AXButton"), kind=kw.pop("kind", "button"),
                   label=label, frame=list(frame) if frame else None, handle=handle, **kw)


def reader_for(*elements):
    """A reader whose live reads still say what the snapshot saw (nothing is stale)."""
    live = {e.handle: {"AXRole": e.role, "AXTitle": e.label} for e in elements if e.handle}
    return FakeReader(live)


def snap(*elements):
    return Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder", "pid": 1},
                    elements=list(elements))


def read_safe_point(*_args: object) -> pointwords.Under:
    """A point read that finds nothing and never touches the screen or Accessibility."""
    return pointwords.Under(readable=True, inside=True, words="", name="")


class Gesture:
    """Records the glides and the drags the executor asks for."""

    def __init__(self):
        self.glides: list = []
        self.drags: list = []

    def glide(self, x, y, *a, **k):
        self.glides.append((x, y))
        return True

    def drag(self, x1, y1, x2, y2, *a, **k):
        self.drags.append((x1, y1, x2, y2))
        return True


@pytest.fixture
def gesture(monkeypatch):
    g = Gesture()
    monkeypatch.setattr(keys, "glide_to", g.glide)
    monkeypatch.setattr(keys, "drag", g.drag)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    return g


class FakeScroller:
    def __init__(self, revealed=True):
        self.revealed = revealed
        self.calls: list = []

    def reveal(self, ax, handle, should_stop=None):
        self.calls.append(handle)
        return self.revealed


def test_the_executor_drags_from_centre_to_centre(gesture):
    a = element(1, "archivo.txt", frame=(100.0, 100.0, 40.0, 20.0), handle="h1")
    b = element(2, "Carpeta", frame=(300.0, 200.0, 60.0, 40.0), handle="h2")
    ex = Executor(reader_for(a, b), AllowAll())
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == DONE
    assert gesture.drags == [(120.0, 110.0, 330.0, 220.0)]
    assert gesture.glides == [(120.0, 110.0)]              # the pointer goes to A before pressing


def test_the_offset_form_ends_at_the_centre_plus_the_offset(gesture):
    a = element(1, "Slider", frame=(100.0, 100.0, 40.0, 20.0), handle="h1")
    ex = Executor(reader_for(a), AllowAll())
    r = ex.run(parse_line("drag #1 120 -30"), snap(a), "es")
    assert r.status == DONE
    assert gesture.drags == [(120.0, 110.0, 240.0, 80.0)]


def test_a_drag_between_two_points_is_counted_from_the_elements_corner(gesture):
    canvas = element(1, "drawing surface 1512 wide 784 high", frame=(0.0, 120.0, 1512.0, 784.0), handle="h1",
                     role="AXImage", kind="canvas", in_web=True)
    ex = Executor(FakeReader({"h1": {"AXRole": "AXImage"}}), AllowAll(),
                  read_point=read_safe_point)      # the live picture has no name of its own

    r = ex.run(parse_line("drag #1 300 200 520 320"), snap(canvas), "es")

    assert r.status == DONE
    assert gesture.drags == [(300.0, 320.0, 520.0, 440.0)]


@pytest.mark.parametrize(("language", "detail"), [
    ("es", "el punto queda fuera del elemento"),
    ("en", "the point is outside the element"),
])
def test_a_point_outside_the_element_is_never_dragged_to(gesture, language: str, detail: str) -> None:
    canvas = element(1, "drawing surface 1512 wide 784 high", frame=(0.0, 120.0, 1512.0, 784.0), handle="h1",
                     role="AXImage", kind="canvas", in_web=True)
    ex = Executor(reader_for(canvas), AllowAll(), read_point=read_safe_point)

    r = ex.run(parse_line("drag #1 300 200 1600 320"), snap(canvas), language)

    assert r.status == FAILED and r.detail == detail
    assert gesture.drags == []


def test_what_is_out_of_view_is_revealed_before_the_drag(gesture):
    a = element(1, "archivo.txt", frame=(10.0, 2000.0, 40.0, 20.0), handle="h1", offscreen=True)
    b = element(2, "Carpeta", frame=(10.0, 2100.0, 60.0, 40.0), handle="h2", offscreen=True)
    live = {"h1": {"AXRole": "AXButton", "AXTitle": "archivo.txt", "AXFrame": [100.0, 100.0, 40.0, 20.0]},
            "h2": {"AXRole": "AXButton", "AXTitle": "Carpeta", "AXFrame": [300.0, 200.0, 60.0, 40.0]}}
    ex = Executor(FakeReader(live), AllowAll())
    ex.scroller = FakeScroller()
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == DONE
    assert ex.scroller.calls == ["h1", "h2"]               # A first, then its destination
    assert gesture.drags == [(120.0, 110.0, 330.0, 220.0)]  # where they now are


def test_a_disabled_source_is_refused(gesture):
    a = element(1, "archivo.txt", handle="h1", enabled=False)
    b = element(2, "Carpeta", handle="h2")
    r = Executor(reader_for(a, b), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == FAILED and "disabled" in r.detail
    assert gesture.drags == []


def test_a_disabled_destination_is_refused(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2", enabled=False)
    r = Executor(reader_for(a, b), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == FAILED and "destination" in r.detail and "disabled" in r.detail
    assert gesture.drags == []


def test_a_source_without_a_place_is_refused(gesture):
    a = element(1, "archivo.txt", frame=None, handle="h1")
    b = element(2, "Carpeta", handle="h2")
    r = Executor(reader_for(a, b), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == FAILED and "place" in r.detail
    assert gesture.drags == []


def test_a_destination_without_a_place_is_refused(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", frame=None, handle="h2")
    r = Executor(reader_for(a, b), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == FAILED and "destination" in r.detail and "place" in r.detail
    assert gesture.drags == []


def test_a_missing_destination_fails(gesture):
    a = element(1, "archivo.txt", handle="h1")
    r = Executor(reader_for(a), AllowAll()).run(parse_line("drag #1 #9"), snap(a), "es")
    assert r.status == FAILED and "#9" in r.detail
    assert gesture.drags == []


def test_a_changed_source_is_stale(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2")
    live = {"h1": {"AXRole": "AXButton", "AXTitle": "otra cosa"},
            "h2": {"AXRole": "AXButton", "AXTitle": "Carpeta"}}
    r = Executor(FakeReader(live), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == [] and gesture.glides == []


def test_a_changed_destination_is_stale(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2")
    live = {"h1": {"AXRole": "AXButton", "AXTitle": "archivo.txt"},
            "h2": {"AXRole": "AXButton", "AXTitle": "otra cosa"}}
    r = Executor(FakeReader(live), AllowAll()).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == []


def test_a_seen_element_drag_is_checked_with_a_fresh_read(gesture):
    a = element(1, "archivo.txt", frame=(0.0, 0.0, 20.0, 20.0), seen=True)
    b = element(2, "Carpeta", frame=(200.0, 100.0, 20.0, 20.0), seen=True)
    reads = []

    def read_point(reader, pid, x, y):
        reads.append((x, y))
        return pointwords.Under(words="archivo.txt" if x == 10.0 else "Carpeta")

    r = Executor(FakeReader({}), AllowAll(), read_point=read_point).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == DONE
    assert gesture.drags == [(10.0, 10.0, 210.0, 110.0)]
    assert reads == [(10.0, 10.0), (210.0, 110.0)]


def test_a_stale_safe_ocr_source_becoming_delete_is_not_dragged(gesture):
    a = element(1, "Save", frame=(0.0, 0.0, 20.0, 20.0), seen=True)
    b = element(2, "Carpeta", frame=(200.0, 100.0, 20.0, 20.0), seen=True)

    def read_point(reader, pid, x, y):
        return pointwords.Under(words="Delete" if x == 10.0 else "Carpeta")

    r = Executor(FakeReader({}), AllowAll(), read_point=read_point).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == []


def test_a_stale_seen_destination_is_not_dragged_onto(gesture):
    a = element(1, "archivo.txt", frame=(0.0, 0.0, 20.0, 20.0), seen=True)
    b = element(2, "Save", frame=(200.0, 100.0, 20.0, 20.0), seen=True)

    def read_point(reader, pid, x, y):
        return pointwords.Under(words="archivo.txt" if x == 10.0 else "Delete")

    r = Executor(FakeReader({}), AllowAll(), read_point=read_point).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == []


def test_a_confirmed_destination_that_changed_before_dispatch_is_not_dragged(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Mover a la papelera", frame=(200.0, 100.0, 20.0, 20.0), seen=True)
    words = iter(("Mover a la papelera", "Carpeta"))

    def read_point(*_args):
        return pointwords.Under(words=next(words))

    r = Executor(reader_for(a, b), AllowAll(), read_point=read_point).run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == []


def test_a_seen_element_without_a_usable_frame_is_stale(gesture):
    a = element(1, "archivo.txt", frame=None, seen=True)
    b = element(2, "Carpeta", frame=(200.0, 100.0, 20.0, 20.0), seen=True)
    r = Executor(FakeReader({}), AllowAll(), read_point=lambda *_: pointwords.Under(words="archivo.txt")).run(
        parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STALE
    assert gesture.drags == []


def test_a_stop_before_the_drag_stops_it(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2")
    ex = Executor(reader_for(a, b), AllowAll())
    ex.stop.set()
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STOPPED
    assert gesture.drags == []


def test_a_stop_during_the_drag_stops_it(monkeypatch):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2")
    ex = Executor(reader_for(a, b), AllowAll())

    def drag(*args, **kwargs):
        ex.stop.set()                                      # the user takes the Mac back mid-drag
        return False                                       # keys.drag released the button

    monkeypatch.setattr(keys, "glide_to", lambda *a, **k: True)
    monkeypatch.setattr(keys, "drag", drag)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == STOPPED


def test_a_dry_run_drags_nothing(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Carpeta", handle="h2")
    ex = Executor(reader_for(a, b), AllowAll(), dry_run=True)
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert r.status == DRY
    assert gesture.drags == [] and gesture.glides == []


def test_a_drag_onto_the_trash_is_asked_about_first(gesture):
    a = element(1, "archivo.txt", handle="h1")
    b = element(2, "Mover a la papelera", handle="h2")
    ex = Executor(reader_for(a, b), DenyAll())
    r = ex.run(parse_line("drag #1 #2"), snap(a, b), "es")
    assert (r.status, r.risk) == (REFUSED, "delete")
    assert gesture.drags == []
