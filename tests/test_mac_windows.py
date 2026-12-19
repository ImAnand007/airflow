from __future__ import annotations

import types

import pytest

from runtime.mac_windows import MacWindows
from runtime.windows import place

SINGLE = (0.0, 25.0, 1440.0, 875.0)


class FakeAX:
    def __init__(self, raw):
        self.raw = raw

    def attrs(self, window, names):
        return dict(self.raw)


def screen(origin, size, visible):
    """The slice of AppKit's NSScreen the geometry reads, as AppKit reports it (bottom left)."""
    ns = types.SimpleNamespace
    return ns(frame=lambda: ns(origin=ns(x=origin[0], y=origin[1]), size=ns(width=size[0], height=size[1])),
              visibleFrame=lambda: ns(origin=ns(x=visible[0], y=visible[1]),
                                      size=ns(width=visible[2], height=visible[3])))


def test_the_appkit_frame_becomes_accessibilitys_top_left_one():
    main = screen((0.0, 0.0), (1440.0, 1000.0), (0.0, 25.0, 1440.0, 875.0))
    left = screen((-1920.0, 0.0), (1920.0, 1080.0), (-1920.0, 25.0, 1920.0, 1055.0))
    on_main = types.SimpleNamespace(ax=FakeAX({"AXPosition": [100.0, 200.0], "AXSize": [900.0, 600.0]}))
    on_left = types.SimpleNamespace(ax=FakeAX({"AXPosition": [-1500.0, 200.0], "AXSize": [900.0, 600.0]}))

    # 1000 - (25 + 875) puts the bottom edge at the top of the menu bar; on the left screen it is
    # the one its centre falls in, and its top sits above the main screen's.
    assert MacWindows(on_main, screens=lambda: [main]).visible_frame("win") == (0.0, 100.0, 1440.0, 875.0)
    assert MacWindows(on_left, screens=lambda: [main, left]).visible_frame("win") == (-1920.0, -80.0, 1920.0, 1055.0)


class FakeWrites:
    def __init__(self, refuses=()):
        self.writes, self.refuses = [], set(refuses)

    def set_attr(self, window, name, value):
        self.writes.append((name, value))
        return 1 if name in self.refuses else 0


class FakeServices:
    kAXValueCGPointType, kAXValueCGSizeType = "point", "size"

    @staticmethod
    def AXValueCreate(kind, numbers):
        return (kind, tuple(numbers))


def mac(writes):
    return MacWindows(types.SimpleNamespace(ax=writes), screens=lambda: [], application_services=lambda: FakeServices)


@pytest.mark.parametrize("direction, written", [
    ("left", [("AXPosition", ("point", (0.0, 25.0))), ("AXSize", ("size", (720.0, 875.0)))]),
    ("center", [("AXPosition", ("point", (270.0, 162.5)))]),      # center keeps the size: only the position
])
def test_a_move_writes_the_position_first_and_the_size_only_when_it_resizes(direction, written):
    writes = FakeWrites()
    ok = mac(writes).move("win", place(direction, SINGLE, (900.0, 600.0)), (0.0, 0.0, 900.0, 600.0))

    assert ok is True
    assert writes.writes == written


def test_a_refused_size_leaves_the_window_where_it_was():
    writes = FakeWrites(refuses={"AXSize"})
    ok = mac(writes).move("win", place("full", SINGLE, (900.0, 600.0)), (100.0, 200.0, 900.0, 600.0))

    assert ok is False
    assert writes.writes == [
        ("AXPosition", ("point", (0.0, 25.0))),       # the position is written first
        ("AXSize", ("size", (1440.0, 875.0))),        # the size is refused
        ("AXPosition", ("point", (100.0, 200.0))),    # ... and the position goes back
    ]


def test_a_move_without_application_services_fails_closed():
    def missing():
        raise ImportError("no ApplicationServices")

    reader = types.SimpleNamespace(ax=FakeWrites())
    windows = MacWindows(reader, screens=lambda: [], application_services=missing)
    assert windows.move("win", place("left", SINGLE, (900.0, 600.0)), (0.0, 0.0, 900.0, 600.0)) is False
