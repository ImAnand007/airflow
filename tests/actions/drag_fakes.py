"""The fakes a drag test needs: an accessibility layer, a reader and a pointer that records."""
from __future__ import annotations

from collections.abc import Callable

from runtime import pointwords
from runtime.axtree import Element, Snapshot


class FakeAX:
    AS = None

    def __init__(self, by_handle=None):
        self.by_handle = by_handle or {}

    def attrs(self, handle, names):
        return dict(self.by_handle.get(handle, {}))


class HostURL:
    """A file address as a host hands it over raw: not a string, read through `absoluteString`."""

    def __init__(self, address: str) -> None:
        self.address = address

    def absoluteString(self) -> str:
        return self.address


class FileAX(FakeAX):
    """An accessibility layer that answers the file an element stands for, and the hit test."""

    def __init__(self, by_handle=None, addresses=None, hits=None):
        super().__init__(by_handle)
        self.addresses = dict(addresses or {})
        self.hits = dict(hits or {})

    def attr_raw(self, handle, name):
        if name == "AXURL" and handle in self.addresses:
            return HostURL(self.addresses[handle])

        return self.by_handle.get(handle, {}).get(name)

    def set_attr(self, handle, name, value):
        return 0

    def element_at(self, pid, x, y):
        return self.hits.get(int(x))


class FakeReader:
    def __init__(self, by_handle=None, ax=None):
        self.ax = ax if ax is not None else FakeAX(by_handle)

    def pump(self, seconds=0.05):
        return None


def element(i, label, frame=(100.0, 100.0, 40.0, 20.0), handle=None, **kw):
    return Element(id=i, role=kw.pop("role", "AXButton"), kind=kw.pop("kind", "button"),
                   label=label, frame=list(frame) if frame else None, handle=handle, **kw)


def live(*elements):
    return {e.handle: {"AXRole": e.role, "AXTitle": e.label} for e in elements if e.handle}


def reader_for(*elements):
    return FakeReader(live(*elements))


def snap(*elements):
    return Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder", "pid": 1},
                    elements=list(elements))


def snap_in_another_app(*elements):
    """A window of an app that is not a file manager: what a drag must not depend on."""
    return Snapshot(app={"name": "App", "bundle_id": "com.example.app", "pid": 1},
                    elements=list(elements))


def read_safe_point(*_args: object) -> pointwords.Under:
    return pointwords.Under(readable=True, inside=True, words="", name="")


class Gesture:
    """A fake pointer that records the glides and the drags the executor asks for."""

    def __init__(self) -> None:
        self.glides: list[tuple[float, float]] = []
        self.drags: list[tuple[float, float, float, float]] = []
        self.on_drag: Callable[[], None] | None = None

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> None:
        pass

    def pointer_position(self) -> tuple[float, float]:
        return (0.0, 0.0)

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y))
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2))
        if self.on_drag is not None:
            self.on_drag()
        return should_stop is None or not should_stop()
