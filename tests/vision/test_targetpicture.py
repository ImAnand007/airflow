"""The picture of a pinned target follows the window the app reports as focused now.

Fakes only: the app's own answers change between reads, and the pixels side resolves the focused
window the way the platform does, so the picture and the tree always show the same window.
"""
from __future__ import annotations

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.axtree import Snapshot, _MainWindowBackend
from runtime.binding import Binding
from runtime.picturebudget import take_context
from runtime.picturescreen import PictureScreen

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
FRAME = [0.0, 0.0, 800.0, 600.0]


class Backend:
    def __init__(self) -> None:
        self.nodes = {
            "app41": {"AXFocusedWindow": "first"},
            "first": {"AXRole": "AXWindow", "AXWindowNumber": 7},
            "second": {"AXRole": "AXWindow", "AXWindowNumber": 8},
        }

    def app_element(self, pid: int) -> str:
        return f"app{int(pid)}"

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: object) -> dict:
        return {name: self.nodes.get(handle, {}).get(name) for name in names}

    def pid_of(self, handle: object) -> int | None:
        text = str(handle)
        return int(text[3:]) if text.startswith("app") and text[3:].isdigit() else None

    def window_id(self, window: object) -> int | None:
        return {"first": 7, "second": 8}.get(window)


class Reader:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.ax = _MainWindowBackend(backend, lambda pid: False)

    def actual_front(self) -> dict:
        return dict(APP)

    def front(self) -> dict:
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self) -> list[dict]:
        return [dict(APP)]

    def pump(self, seconds: float = 0.05) -> None:
        return None


class Pixels:
    """The pixels side resolves the focused window of the app, as the platform does."""

    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.image = object()
        self.grabs: list[int] = []

    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int | None, list[float]]:
        focused = self.backend.nodes["app41"]["AXFocusedWindow"]
        return self.backend.window_id(focused), FRAME.copy()

    def grab_window(self, window_number: int) -> object | None:
        self.grabs.append(window_number)
        return self.image


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def background_work_enabled():
    """The shipped settings keep a target pinned while another app is in front."""
    preferences.reset()
    yield
    preferences.reset()


def context(binding: Binding):
    return take_context(Snapshot(app=dict(APP), window="Notes", binding=binding))


def test_the_picture_follows_the_window_the_app_focuses_now():
    backend = Backend()
    reader = Reader(backend)
    pixels = Pixels(backend)
    command_target.pin(reader)
    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    first = screen.capture(context(Binding("first")))
    assert first is not None and first.number == 7

    backend.nodes["app41"]["AXFocusedWindow"] = "second"
    second = screen.capture(context(Binding("second")))

    assert second is not None and second.number == 8 and pixels.grabs == [7, 8]


def test_a_read_of_the_window_the_app_left_is_refused():
    backend = Backend()
    reader = Reader(backend)
    pixels = Pixels(backend)
    command_target.pin(reader)
    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    backend.nodes["app41"]["AXFocusedWindow"] = "second"

    assert screen.capture(context(Binding("first"))) is None and pixels.grabs == []
