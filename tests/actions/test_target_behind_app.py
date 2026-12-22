"""A target app behind another app: read, pictured and pressed in its own process, with no wait.

The fake models the host: while the app is not active, the attributes that name its window answer
nothing with "cannot complete", a container comes back as a walkable non-list and a frame as an
opaque value. The window resolved while the app was in front keeps answering, which is what lets a
command go on working behind the user's app.
"""
from __future__ import annotations

import itertools
import time
from types import SimpleNamespace

import pytest

from runtime import executor
from runtime import pinning
from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot, _MainWindowBackend
from runtime.binding import Binding
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.fast import config
from runtime.picturebudget import take_context
from runtime.picturescreen import Captured, PictureScreen
from runtime.result import Result
from runtime.safety import AllowAll
from tests.actions.background_fakes import FakeEvents
from tests.actions.test_background_host_types import HostArray, HostValue
from tests.support.vision_pixels import Pixels

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
WINDOW_NUMBER = 7
READ_IN_SECONDS = 0.2
CANNOT_COMPLETE = -25204
ACTION_UNSUPPORTED = -25206
WINDOW_ATTRIBUTES = ("AXFocusedWindow", "AXMainWindow", "AXWindows")
BUTTON_FRAME = [100.0, 100.0, 40.0, 20.0]


class Actions:
    def __init__(self) -> None:
        self.performed = []

    def AXUIElementCopyActionNames(self, handle, output):
        return 0, ["AXPress"]

    def AXUIElementPerformAction(self, handle, name):
        self.performed.append((handle, name))
        return ACTION_UNSUPPORTED


class Backend:
    """The host's accessibility backend for the pinned app, its window and the app in front."""

    def __init__(self) -> None:
        self.active = True
        self.last_error = 0
        self.AS = Actions()
        self.nodes = {
            f"app{NOTES['pid']}": {"AXRole": "AXApplication", "AXFocusedWindow": "win",
                                   "AXMainWindow": "win", "AXWindows": ["win"]},
            "win": {"AXRole": "AXWindow", "AXTitle": "Notas", "AXWindowNumber": WINDOW_NUMBER,
                    "AXChildren": ["b"]},
            "b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXFrame": BUTTON_FRAME},
            f"app{MUSIC['pid']}": {"AXRole": "AXApplication", "AXFocusedWindow": "music"},
            "music": {"AXRole": "AXWindow", "AXTitle": "Musica"},
        }

    def go_behind(self) -> None:
        """Leave the app running and busy: it no longer names its window, the window still answers."""
        self.active = False

    def attr_raw(self, handle, name):
        if not self.active and str(handle).startswith("app") and name in WINDOW_ATTRIBUTES:
            self.last_error = CANNOT_COMPLETE
            return None
        node = self.nodes.get(handle)
        if node is None or name not in node:
            self.last_error = CANNOT_COMPLETE
            return None
        self.last_error = 0
        value = node[name]
        if name == "AXChildren" or name == "AXWindows":
            return HostArray(value)
        if name == "AXFrame":
            return HostValue()
        return value

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def element_at(self, pid, x, y):
        left, top, width, height = BUTTON_FRAME
        return "b" if left <= x <= left + width and top <= y <= top + height else "win"

    def app_element(self, pid):
        return f"app{int(pid)}"

    def pid_of(self, handle):
        text = str(handle)
        if text.startswith("app") and text[3:].isdigit():
            return int(text[3:])
        return None

    def set_attr(self, handle, name, value):
        self.nodes.setdefault(handle, {})[name] = value
        return 0


class Reader:
    """A reader whose backend is behind the wrapper production installs, with the user's app."""

    def __init__(self) -> None:
        self.backend = Backend()
        self.ax = _MainWindowBackend(self.backend, lambda pid: False)
        self.user_app = dict(MUSIC)
        self.pumped = 0

    def actual_front(self) -> dict:
        return dict(self.user_app)

    def front(self) -> dict:
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self) -> list[dict]:
        return [dict(NOTES), dict(MUSIC)]

    def pump(self, seconds: float = 0.05) -> None:
        self.pumped += 1


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    monkeypatch.setitem(config(), "background", {"enabled": True, "bring_forward": True})


def target_behind_another_app() -> Reader:
    """The app pinned while it was in front, then another app in front of it."""
    reader = Reader()
    assert command_target.pin(reader, app_path=NOTES["path"]) is not None
    reader.backend.go_behind()
    return reader


def read_window_elements(reader: Reader) -> list:
    """The elements of the window a read walks: the window the pinned app answers, as the host does."""
    app = reader.ax.app_element(NOTES["pid"])
    window = reader.ax.attr_raw(app, "AXFocusedWindow")
    if window is None:
        return []
    return list(reader.ax.attr_raw(window, "AXChildren") or ())


def press_the_button(reader: Reader, events: FakeEvents) -> Result:
    executor = Executor(reader, AllowAll())
    executor.pid_events = events
    button = Element(id=1, role="AXButton", kind="button", label="Archivo", frame=list(BUTTON_FRAME), handle="b")
    return executor.run(parse_line("press #1"), Snapshot(app=dict(NOTES), elements=[button]), "en")


def picture_of_its_window(reader: Reader, pixels: Pixels) -> Captured | None:
    screen = PictureScreen(reader, lambda: True, lambda: pixels)
    binding = Binding("win")
    return screen.capture(take_context(Snapshot(app=dict(NOTES), window="Notas", binding=binding)))


def test_a_target_behind_another_app_is_read_as_its_window_and_its_elements():
    reader = target_behind_another_app()

    assert read_window_elements(reader) == ["b"]


def test_a_target_behind_another_app_is_pictured_by_its_window_number():
    reader = target_behind_another_app()

    captured = picture_of_its_window(reader, Pixels())

    assert captured is not None and captured.number == WINDOW_NUMBER


def test_a_press_in_a_target_behind_another_app_goes_to_its_process():
    reader = target_behind_another_app()
    events = FakeEvents()
    events.on_click = lambda: reader.backend.nodes["b"].update(AXTitle="Listo")

    result = press_the_button(reader, events)

    assert result.status == DONE and events.clicks == [(120.0, 110.0, NOTES["pid"])]


def test_nothing_waits_before_the_read_that_the_first_plan_is_made_on():
    reader = target_behind_another_app()
    started = time.monotonic()

    reader.front()
    read_window_elements(reader)
    picture_of_its_window(reader, Pixels())

    assert time.monotonic() - started < READ_IN_SECONDS
    assert reader.pumped == 0


def test_with_background_off_an_open_never_pins(monkeypatch):
    monkeypatch.setitem(config(), "background", {"enabled": False, "bring_forward": False})
    reader = Reader()

    assert command_target.move(reader, NOTES["path"]) is None
    assert command_target.current() is None


def test_a_background_open_that_never_appears_is_not_reported_done(monkeypatch):
    reader = target_behind_another_app()
    monkeypatch.setattr(executor.apps, "resolve", lambda name: ("/Applications/Ghost.app", "exact"))
    monkeypatch.setattr(executor.apps, "is_browser", lambda path: False)
    monkeypatch.setattr(executor.subprocess, "run", lambda argv, *args, **kwargs: SimpleNamespace(returncode=0))
    ticks = itertools.count()
    pinning.use_clock(lambda: float(next(ticks)) * 100.0)
    try:
        result = Executor(reader, AllowAll()).run(
            parse_line('open_app "Ghost"'), Snapshot(app=dict(NOTES)), "en")
    finally:
        pinning.use_clock(time.monotonic)

    assert result.status == FAILED and result.detail == "Ghost did not appear"
    assert command_target.current() is not None and command_target.current().pid == NOTES["pid"]


def test_a_background_page_opened_in_another_browser_moves_the_target(monkeypatch):
    reader = target_behind_another_app()
    monkeypatch.setattr(
        executor.subprocess, "run", lambda argv, *args, **kwargs: SimpleNamespace(returncode=0, stderr=""))
    executor_under_test = Executor(reader, AllowAll())
    executor_under_test.browser = MUSIC["path"]

    result = executor_under_test.run(parse_line('open_url "https://example.com"'), Snapshot(app=dict(NOTES)), "en")

    assert result.status == DONE
    assert command_target.current() is not None and command_target.current().pid == MUSIC["pid"]


def test_a_stop_while_resolving_an_app_never_launches_it(monkeypatch):
    reader = target_behind_another_app()
    launched = []
    monkeypatch.setattr(
        executor.subprocess, "run",
        lambda argv, *args, **kwargs: launched.append(argv) or SimpleNamespace(returncode=0))
    executor_under_test = Executor(reader, AllowAll())

    def resolve_and_stop(name):
        executor_under_test.stop.set()
        return ("/Applications/Ghost.app", "exact")

    monkeypatch.setattr(executor.apps, "resolve", resolve_and_stop)

    result = executor_under_test.run(parse_line('open_app "Ghost"'), Snapshot(app=dict(NOTES)), "en")

    assert result.status == STOPPED and launched == []


def test_a_shortcut_goes_to_the_session_stream_when_the_app_focuses_the_pinned_window(monkeypatch):
    reader = Reader()
    reader.user_app = dict(NOTES)
    assert command_target.pin_window(reader, app_path=NOTES["path"]) is not None
    pressed = []
    monkeypatch.setattr(executor.keys, "press", lambda combo, *args, **kwargs: pressed.append(combo))

    result = Executor(reader, AllowAll()).run(parse_line("select all"), Snapshot(app=dict(NOTES)), "en")

    assert result.status == DONE and pressed == ["cmd+a"]
