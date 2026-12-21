"""A window among windows of the same size is pictured only when it is identified exactly.

The fakes model the real Mac: one process keeps six windows at one frame, the accessibility layer
calls one of them focused, most apps report no window number, and the pixels side resolves the
focused window the way `runtime/host/recognition.py: window_of` does.
"""
from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.host.recognition import the_focused
from runtime.picturebudget import take_context
from runtime.picturescreen import PictureScreen

FRAME = [0.0, 0.0, 800.0, 600.0]
APP = {"pid": 4, "bundle_id": "org.example.browser", "name": "Browser", "path": "/Applications/Browser.app"}
FOCUSED = "focused"
OTHER = "other"
FOCUSED_ID = 31
OTHER_ID = 32
CANDIDATES = [(FOCUSED_ID, FRAME)] + [(FOCUSED_ID + step, FRAME) for step in range(1, 6)]


def _window(number: int) -> dict:
    return {"kCGWindowNumber": number, "kCGWindowOwnerPID": APP["pid"], "kCGWindowLayer": 0,
            "kCGWindowBounds": {"X": FRAME[0], "Y": FRAME[1], "Width": FRAME[2], "Height": FRAME[3]}}


class RawAccessibility:
    """The app's own answers: one window is focused, and no window carries a number of its own."""

    def __init__(self, resolves: bool) -> None:
        self.resolves = resolves

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if name in ("AXFocusedWindow", "AXMainWindow"):
            return FOCUSED
        return "AXWindow" if name == "AXRole" else None

    def attr(self, handle: object, name: str) -> object:
        return None

    def attrs(self, handle: object, names: object) -> dict:
        return {"AXPosition": FRAME[:2], "AXSize": FRAME[2:]}

    def pid_of(self, handle: object) -> int:
        return APP["pid"]

    def window_id(self, window: object) -> int | None:
        if not self.resolves:
            return None
        return FOCUSED_ID if window == FOCUSED else OTHER_ID


class PinnedAccessibility:
    """What the reader answers while a command is pinned: the pinned window is the focused one to
    the caller, while the app itself still calls another window focused."""

    def __init__(self, raw: RawAccessibility, pinned: object) -> None:
        self.ax = raw
        self._raw, self._pinned = raw, pinned

    def app_element(self, pid: int) -> int:
        return self._raw.app_element(pid)

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return self._pinned
        return self._raw.attr_raw(handle, name)

    def attr(self, handle: object, name: str) -> object:
        return self._raw.attr(handle, name)


class Reader:
    def __init__(self, resolves: bool = True, pinned: object | None = None) -> None:
        raw = RawAccessibility(resolves)
        self.ax = PinnedAccessibility(raw, pinned) if pinned is not None else raw

    def actual_front(self) -> dict[str, object]:
        return dict(APP)

    def window_infos(self) -> list:
        return [_window(number) for number, _ in CANDIDATES]


class Pixels:
    """The pixels side resolves the focused window as the platform does: the frontmost of the ones
    that share the focused frame."""

    def __init__(self) -> None:
        self.image = object()
        self.grabs = 0

    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return the_focused(list(CANDIDATES), FRAME)

    def grab_window(self, window_number: int) -> object | None:
        self.grabs += 1
        return self.image if window_number == FOCUSED_ID else None


@pytest.fixture(autouse=True)
def looking(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    monkeypatch.setitem(config(), "background", {"enabled": True, "bring_forward": True})
    command_target.clear()
    yield
    command_target.clear()


def _context(window: object):
    return take_context(Snapshot(app=dict(APP), window="Browser", binding=Binding(window)))


def test_the_focused_window_of_six_at_one_frame_is_pictured() -> None:
    reader, pixels = Reader(), Pixels()
    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    assert screen.grab(_context(FOCUSED)) == (pixels.image, FRAME)
    assert pixels.grabs == 1


def test_a_window_that_is_not_focused_is_refused_when_its_id_cannot_be_known() -> None:
    reader, pixels = Reader(resolves=False, pinned=OTHER), Pixels()
    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    assert screen.grab(_context(OTHER)) == (None, None)
    assert pixels.grabs == 0
