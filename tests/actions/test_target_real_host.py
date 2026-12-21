"""The pinned window against what the real Mac returns: found live, known to be behind, and
hit-tested through the accessibility hit test.

Every test uses fakes, and the fakes model the real host: the reader wraps its backend in
`runtime/axtree.py`'s pinned-window wrapper that answers AXFocusedWindow itself, a container
walks as a non-list, a frame comes back opaque, and a failed read leaves its AX error behind.
"""
from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime import targetwindow
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot, _MainWindowBackend
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll
from tests.actions.test_background_host_types import HostArray, HostValue

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}


class RecordingAX:
    """A backend that hands its raw values over as the host does: a container is a walkable
    non-list, a frame is opaque, and a read of an element the app does not answer leaves its error."""

    def __init__(self, nodes=None, errors=None) -> None:
        self.nodes = dict(nodes or {})
        self.errors = dict(errors or {})
        self.last_error = 0
        self.pressed = []
        self.reads = 0

    def attr_raw(self, handle, name):
        self.reads += 1
        node = self.nodes.get(handle)
        if node is None:
            self.last_error = self.errors.get(handle, -25204)
            return None
        self.last_error = 0
        value = node.get(name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()
        return value

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def app_element(self, pid):
        return f"app{int(pid)}"

    def pid_of(self, handle):
        if isinstance(handle, str) and handle.startswith("app") and handle[3:].isdigit():
            return int(handle[3:])
        return None

    def set_attr(self, handle, name, value):
        self.nodes.setdefault(handle, {})[name] = value
        return 0


class ScreenReader:
    """A reader over a backend, with the app the system has in front."""

    def __init__(self, ax, front, running=None) -> None:
        self.ax = ax
        self._front = front
        self._running = list(running or [front])

    def actual_front(self):
        return dict(self._front)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self):
        return [dict(record) for record in self._running]

    def pump(self, seconds) -> None:
        return None


def wrapped(nodes=None, errors=None, front=NOTES, running=None) -> ScreenReader:
    """A reader whose backend is behind `_MainWindowBackend`, as production is."""
    backend = RecordingAX(nodes, errors)
    return ScreenReader(_MainWindowBackend(backend, lambda pid: False), front, running)


def pinned(reader, number=77) -> None:
    """Pin the front app's window, with the app staying in front."""
    command_target.pin_window(reader)
    assert command_target.current() is not None and command_target.current().window_number == number


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)


# ---- finding a running app without the workspace's list ---------------------------------------

def test_a_running_app_is_found_by_its_process_when_the_workspace_list_is_stale():
    reader = liveapps_search(owner_pids=[NOTES["pid"]], listed=[])

    found = command_target.running_app(reader, NOTES["path"])

    assert found == NOTES


def test_a_running_app_is_found_from_a_reader_that_lists_its_apps():
    class Listed:
        def running_apps(self):
            return [dict(MUSIC)]

    assert command_target.running_app(Listed(), MUSIC["path"]) == MUSIC


def liveapps_search(owner_pids, listed):
    apps = {record["pid"]: record for record in (NOTES, MUSIC)}

    class Reader:
        def app_by_pid(self, pid):
            return apps.get(pid)

        def window_owner_pids(self):
            return list(owner_pids)

        def running_apps(self):
            return list(listed)

    return Reader()


# ---- a busy app that does not answer -----------------------------------------------------------

def test_a_busy_app_that_does_not_answer_in_time_keeps_the_pin():
    target = command_target.Target(pid=41, bundle_id="", path="", name="", window="win", window_number=77)
    reader = wrapped(errors={"win": -25204})

    assert target.is_alive(reader) is True


def test_an_element_the_system_calls_invalid_ends_the_pin():
    target = command_target.Target(pid=41, bundle_id="", path="", name="", window="win", window_number=77)
    reader = wrapped(errors={"win": -25202})

    assert target.is_alive(reader) is False


def test_a_window_the_app_still_answers_is_alive():
    target = command_target.Target(pid=41, bundle_id="", path="", name="", window="win", window_number=77)
    reader = wrapped({"win": {"AXRole": "AXWindow", "AXChildren": ["child"]}})

    assert target.is_alive(reader) is True


# ---- an unsupported AX action verified by the hit test -----------------------------------------

class HitTestAS:
    def __init__(self, ax) -> None:
        self.ax = ax

    def AXUIElementPerformAction(self, handle, name):
        return self.ax.press_error if name == "AXPress" else 0

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, []

    def AXUIElementCopyElementAtPosition(self, application, x, y, output):
        return 0, self.ax.hit


class PressAX(RecordingAX):
    def __init__(self, nodes=None) -> None:
        super().__init__(nodes)
        self.hit = None
        self.press_error = 0
        self.AS = HitTestAS(self)


class Hands:
    def __init__(self) -> None:
        self.clicks = []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y))
        return True

    def glide_to(self, x, y, ms=180, should_stop=None):
        return True

    def pointer_position(self):
        return 0.0, 0.0


def press_on_a_button(ax, hands):
    reader = ScreenReader(ax, NOTES)
    element = Element(id=1, role="AXButton", kind="button", label="Archivo",
                      frame=[100.0, 100.0, 40.0, 20.0], handle="b")
    return Executor(reader, AllowAll(), input_device=hands).run(
        parse_line("press #1"), Snapshot(app=dict(NOTES), elements=[element]), "en")


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr("runtime.executor.time.sleep", lambda seconds: None)


def test_an_unsupported_press_is_clicked_when_the_hit_test_names_the_element(quiet):
    ax = PressAX({"b": {"AXRole": "AXButton", "AXTitle": "Archivo"}})
    ax.press_error, ax.hit = -25206, "b"
    hands = Hands()

    result = press_on_a_button(ax, hands)

    assert result.status == DONE and result.detail == "unsupported AX action; verified at its place"
    assert hands.clicks == [(120.0, 110.0)]


def test_an_unsupported_press_is_not_clicked_when_another_element_is_at_the_place(quiet):
    ax = PressAX({"b": {"AXRole": "AXButton", "AXTitle": "Archivo"},
                  "other": {"AXRole": "AXButton", "AXTitle": "Borrar todo"}})
    ax.press_error, ax.hit = -25206, "other"
    hands = Hands()

    result = press_on_a_button(ax, hands)

    assert result.status == FAILED and hands.clicks == []


class Browser:
    """A reader over a browser whose focused window is a transient bubble of unknown kind."""

    def __init__(self) -> None:
        self.ax = RecordingAX({
            "app61": {"AXFocusedWindow": "bubble", "AXMainWindow": "main"},
            "bubble": {"AXRole": "AXWindow", "AXSubrole": "AXUnknown"},
            "main": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXWindowNumber": 3}})

    def app_by_pid(self, pid):
        return {"bundle_id": "com.google.Chrome", "pid": pid}


def test_a_binding_skips_a_browsers_transient_bubble():
    reader = Browser()

    window, number = targetwindow.window_of(reader, 61)

    assert window == "main" and number == 3
