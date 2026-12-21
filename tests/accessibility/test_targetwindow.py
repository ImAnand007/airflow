"""The window a read follows for a pinned target: whatever window the app reports as focused now.

Fakes only: the app's own answers change between reads, as they do after a key opens a window, and
a sheet the app focuses resolves to the window it hangs from.
"""
from __future__ import annotations

import pytest

import tests.support.axfakes as F
from runtime import preferences
from runtime import target as command_target
from runtime.axtree import _MainWindowBackend, capture
from runtime import targetwindow
from tests.support.hostfakes import HostArray, HostValue


class HostCountingAX(F.CountingAX):
    """A backend that hands its raw values over as the host does: a container is a walkable
    non-list and a frame is opaque."""

    def attr_raw(self, element: str, name: str) -> object:
        value = super().attr_raw(element, name)
        if name in ("AXChildren", "AXWindows") and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()
        return value

    def attr(self, element: str, name: str) -> object:
        return self.nodes.get(element, {}).get(name)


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


def two_windows() -> dict[str, dict]:
    return {
        "app": {"AXFocusedWindow": "first", "AXMainWindow": "first", "AXMenuBar": None},
        "first": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "First",
                  "AXFrame": [0, 0, 800, 600], "AXChildren": ["first field"]},
        "first field": {"AXRole": "AXTextArea", "AXValue": "old", "AXFrame": [10, 10, 200, 40]},
        "second": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Second",
                   "AXFrame": [0, 0, 800, 600], "AXChildren": ["second field"]},
        "second field": {"AXRole": "AXTextArea", "AXValue": "new", "AXFrame": [10, 10, 200, 40],
                         "AXFocused": True},
    }


def reader_with(nodes: dict[str, dict]) -> F.FakeReader:
    reader = F.FakeReader(HostCountingAX(nodes))
    reader.ax = _MainWindowBackend(reader.ax, lambda pid: False)
    return reader


def test_the_next_read_shows_the_window_the_app_focuses_now():
    nodes = two_windows()
    reader = reader_with(nodes)
    command_target.pin(reader)

    first = capture(reader, menus=False)
    assert first.window == "First"

    nodes["app"]["AXFocusedWindow"] = "second"
    nodes["app"]["AXMainWindow"] = "second"

    second = capture(reader, menus=False)

    assert second.window == "Second"
    assert [element.value for element in second.elements if element.focused] == ["new"]


def test_a_sheet_the_app_focuses_is_read_as_its_window():
    nodes = F.with_sheet(F.heavy_page())
    nodes["app"]["AXFocusedWindow"] = "sheet"
    nodes["sheet"]["AXParent"] = "window"
    reader = reader_with(nodes)

    snap = capture(reader, menus=False)

    assert snap.window == "A heavy page" and snap.dialog == "sheet" and snap.scope == "sheet"


def test_the_first_window_of_a_host_container_is_read_when_the_app_names_none():
    nodes = {"app": {"AXWindows": ["win"]}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}}
    reader = reader_with(nodes)

    window, number = targetwindow.window_of(reader, F.APP["pid"])

    assert window == "win" and number == 77
