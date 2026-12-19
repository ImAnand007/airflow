"""Working in a window that is not in front: the target, the keys, the pointer and the watcher.

Every test uses fakes: the accessibility layer is a dictionary, Quartz and the commands are
recorded, and no app, window or process of this Mac is touched.
"""
import sys
import types
from types import SimpleNamespace

import pytest

from runtime import axtree, executor, keys
from runtime import live as live_mod
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STALE, Result, Executor
from runtime.fast import READY, Step
from runtime.host import events
from runtime.live import LiveCommand
from runtime.safety import AllowAll, Confirmer, StopFlag
from runtime.takeover import TakeoverWatcher

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61,
          "path": "/Applications/Google Chrome.app"}


class FakeAS:
    def __init__(self):
        self.performed = []
        self.press_error = 0

    def AXUIElementPerformAction(self, handle, name):
        self.performed.append((handle, name))
        return self.press_error if name == "AXPress" else 0

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, []


class FakeAX:
    """Nodes by handle, with the app element of a pid and the window the system says is in front."""

    def __init__(self):
        self.nodes = {}
        self.AS = FakeAS()
        self.sets = []
        self.hit = None
        self.front_pid = 0
        self.refuse_focus = False

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name == "AXFocused" and self.refuse_focus:
            return -25200
        if name == "AXFrontmost" and self._pid_of(handle) is not None:
            self.front_pid = self._pid_of(handle)
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid):
        return f"app{int(pid)}"

    def pid_of(self, handle):
        return self._pid_of(handle)

    def element_at(self, pid, x, y):
        return self.hit

    @staticmethod
    def _pid_of(handle):
        if isinstance(handle, str) and handle.startswith("app") and handle[3:].isdigit():
            return int(handle[3:])
        return None


class FakeReader:
    """A front app, the app actually in front, and the processes that are running."""

    def __init__(self, other=None, front=None, running=()):
        self.other = other or front or FINDER
        self.front_record = front or self.other
        self.running = list(running) + [self.front_record, self.other]
        self.by_pid = {record["pid"]: record for record in self.running}
        self.ax = FakeAX()
        self.ax.front_pid = self.front_record["pid"]

    def actual_front(self):
        return self.by_pid.get(self.ax.front_pid, self.other)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self):
        return self.running

    def pump(self, seconds):
        return None


class Hands:
    def __init__(self):
        self.clicks, self.drags, self.glides = [], [], []
        self.rings, self.moves = [], []
        self.position = (0.0, 0.0)
        self.idle_in_seconds = 60.0

    def pointer_position(self):
        return self.position

    def pointer_idle_seconds(self):
        return self.idle_in_seconds

    def move_pointer(self, x, y):
        self.moves.append((x, y))
        self.position = (x, y)

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y, count, button, settle_s, should_stop))
        self.position = (x, y)

    def drag(self, x1, y1, x2, y2, ms=350, should_stop=None):
        self.drags.append((x1, y1, x2, y2, ms, should_stop))
        return should_stop is None or not should_stop()

    def glide_to(self, x, y, ms=180, should_stop=None):
        self.glides.append((x, y, ms, should_stop))
        return should_stop is None or not should_stop()

    def ring(self, frame, label):
        self.rings.append((frame, label))


class FakeScroller:
    def __init__(self):
        self.pages = []

    def page(self, direction, should_stop=None):
        self.pages.append(direction)
        return True

    def edge(self, direction, should_stop=None):
        self.pages.append(direction)
        return True

    def reveal(self, ax, handle, should_stop=None):
        return True


class FakeEvent:
    def __init__(self):
        self.fields = {}
        self.point = (0.0, 0.0)


class FakeQuartz(types.ModuleType):
    """The slice of Quartz keys.py uses, keeping where each event was posted."""

    def __init__(self):
        super().__init__("Quartz")
        self.posted = []
        self.posted_to = []
        self.kCGEventSourceUserData = 45
        self.kCGHIDEventTap = 0
        self.kCGSessionEventTap = 1
        self.kCGEventLeftMouseUp = 2
        self.kCGEventLeftMouseDown = 1
        self.kCGEventLeftMouseDragged = 6
        self.kCGEventMouseMoved = 5
        self.kCGMouseButtonLeft = 0
        self.kCGEventFlagMaskCommand = 1 << 20
        self.kCGEventFlagMaskShift = 1 << 17
        self.kCGEventFlagMaskAlternate = 1 << 19
        self.kCGEventFlagMaskControl = 1 << 18

    def CGEventCreateKeyboardEvent(self, src, code, down):
        event = FakeEvent()
        event.code, event.down = code, down
        return event

    def CGEventCreateMouseEvent(self, src, kind, pos, button):
        event = FakeEvent()
        event.kind, event.point = kind, (float(pos[0]), float(pos[1]))
        return event

    def CGEventCreate(self, src):
        return FakeEvent()

    def CGEventGetLocation(self, ev):
        return SimpleNamespace(x=ev.point[0], y=ev.point[1])

    def CGEventKeyboardSetUnicodeString(self, ev, length, text):
        ev.text = text

    def CGEventSetFlags(self, ev, flags):
        ev.flags = flags

    def CGEventSetIntegerValueField(self, ev, field, value):
        ev.fields[field] = value

    def CGEventGetIntegerValueField(self, ev, field):
        return ev.fields.get(field, 0)

    def CGEventPost(self, tap, ev):
        self.posted.append(ev)

    def CGEventPostToPid(self, pid, ev):
        self.posted_to.append((int(pid), ev))


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(executor.time, "sleep", lambda seconds: None)


@pytest.fixture(autouse=True)
def no_decisions(monkeypatch):
    monkeypatch.setattr(LiveCommand, "_note", lambda self, note, route, r: None)


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)


@pytest.fixture
def hands(monkeypatch):
    made = Hands()
    monkeypatch.setattr(Executor, "_background_pointer", made)
    return made


@pytest.fixture
def quartz(monkeypatch, keyboard_guard):
    fake = FakeQuartz()
    monkeypatch.setitem(sys.modules, "Quartz", fake)
    events.use_keyboard(fake)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def pin(reader, record=NOTES, window="win", number=77):
    reader.by_pid[record["pid"]] = record
    reader.ax.front_pid = record["pid"]
    reader.ax.nodes[f"app{record['pid']}"] = {"AXFocusedWindow": window, "AXMainWindow": window}
    reader.ax.nodes[window] = {"AXRole": "AXWindow", "AXWindowNumber": number}
    pinned = command_target.pin(reader)
    reader.ax.front_pid = reader.other["pid"]              # the user goes to another app
    return pinned


def element(handle="b", role="AXButton", kind="button", label="Archivo", frame=(100.0, 100.0, 40.0, 20.0), id=1, **kw):
    return Element(id=id, role=role, kind=kind, label=label, frame=list(frame) if frame else None, handle=handle, **kw)


def snapshot(record=NOTES, *elements):
    return Snapshot(app=dict(record), elements=list(elements))


def live_nodes(element=("b", "AXButton", "Archivo")):
    handle, role, title = element
    return {handle: {"AXRole": role, "AXTitle": title}, "win": {"AXRole": "AXWindow"}}


# ---- the setting and the default path ------------------------------------------------------

def test_the_shipped_setting_keeps_background_work_off():
    assert command_target.is_enabled() is False
    assert command_target.brings_window_forward() is True


def test_with_it_off_nothing_is_pinned_and_the_keys_go_to_the_keyboard(quartz):
    reader = FakeReader()
    assert command_target.pin(reader) is None

    keys.press("cmd+l")

    assert len(quartz.posted) == 2 and quartz.posted_to == []
    assert all(keys.is_ours(event) for event in quartz.posted)


# ---- keys -----------------------------------------------------------------------------------

def test_keys_go_to_the_pinned_process_and_nowhere_else(enabled, quartz):
    reader = FakeReader()
    pin(reader)

    keys.press("cmd+l", pid=NOTES["pid"])
    keys.type_text("hola", delay=0.0, pid=NOTES["pid"])

    assert quartz.posted == []
    assert {pid for pid, _ in quartz.posted_to} == {NOTES["pid"]}
    assert all(keys.is_ours(event) for _, event in quartz.posted_to)


def test_typing_in_a_background_target_sends_every_key_to_its_process(enabled, quartz):
    reader = FakeReader()
    pin(reader)
    reader.ax.nodes["b"] = {"AXRole": "AXTextArea", "AXTitle": "", "AXFocused": True}
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "b"
    field = element(handle="b", role="AXTextArea", kind="textarea", label="")
    ex = Executor(reader, AllowAll())
    ex.run(parse_line('type #1 "hola"'), snapshot(NOTES, field), "es")

    assert quartz.posted == []
    assert quartz.posted_to and {pid for pid, _ in quartz.posted_to} == {NOTES["pid"]}


# ---- reading --------------------------------------------------------------------------------

def test_the_reader_answers_the_pinned_app_and_window_while_another_app_is_in_front(enabled):
    reader = FakeReader(other=MUSIC)
    pin(reader)

    assert command_target.pinned_front(reader)["pid"] == NOTES["pid"]
    assert reader.front()["pid"] == NOTES["pid"]                 # the command keeps its app
    backend = axtree._MainWindowBackend(reader.ax, lambda pid: False)
    assert backend.attr_raw(reader.ax.app_element(NOTES["pid"]), "AXFocusedWindow") == "win"
    reader.ax.nodes[f"app{MUSIC['pid']}"] = {"AXFocusedWindow": "music"}
    assert backend.attr_raw(reader.ax.app_element(MUSIC["pid"]), "AXFocusedWindow") == "music"


def test_a_closed_target_window_stops_the_command(enabled):
    reader = FakeReader(other=MUSIC)
    pinned = pin(reader)
    del reader.ax.nodes["win"]

    result = Executor(reader, AllowAll()).run(parse_line("press #1"), snapshot(NOTES, element(handle="b")), "es")

    assert result.status == FAILED and result.detail == "its window was closed"
    assert command_target.current() is None and command_target.window_closed() and not pinned.is_alive(reader)


def test_a_window_closed_while_reading_is_unpinned_and_the_command_is_told(enabled):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    del reader.ax.nodes["win"]

    assert command_target.pinned_front(reader) is None
    assert command_target.current() is None and command_target.window_closed()

    result = Executor(reader, AllowAll()).run(parse_line("press #1"), snapshot(NOTES, element(handle="b")), "es")

    assert result.status == FAILED and result.detail == "its window was closed"


def test_another_window_of_the_same_app_in_front_leaves_the_pinned_window_behind(enabled):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.front_pid = NOTES["pid"]
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "other", "AXMainWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}

    assert command_target.is_target_behind(reader)


def test_the_pinned_window_itself_in_front_is_not_behind(enabled):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.front_pid = NOTES["pid"]

    assert not command_target.is_target_behind(reader)


# ---- the pointer ----------------------------------------------------------------------------

def unsupported_button(hands):
    nodes = live_nodes()
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update(nodes)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.hit = "b"
    pin(reader)
    item = element()
    return Executor(reader, AllowAll(), input_device=hands), reader, item


def test_a_pointer_fallback_fails_without_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    ex, reader, item = unsupported_button(hands)

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert hands.clicks == [] and reader.ax.front_pid == MUSIC["pid"]


def test_a_pointer_fallback_brings_the_window_forward_for_that_action(enabled, hands, monkeypatch):
    ex, reader, item = unsupported_button(hands)
    front_at_click = []
    monkeypatch.setattr(hands, "click", lambda *a, **k: front_at_click.append(reader.ax.front_pid) or Hands.click(hands, *a, **k))

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == DONE and "brought to the front for this" in result.detail
    assert hands.clicks == [(120.0, 110.0, 1, "left", 0.04, None)]
    assert front_at_click == [NOTES["pid"]]


def test_a_window_that_cannot_be_brought_forward_is_not_clicked(enabled, hands, monkeypatch):
    ex, reader, item = unsupported_button(hands)
    monkeypatch.setattr(command_target.Target, "bring_forward", lambda self, other: False)

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == FAILED and "could not be brought" in result.detail and hands.clicks == []


def test_a_drag_fails_without_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update({"a": {"AXRole": "AXRow", "AXTitle": "uno"}, "b": {"AXRole": "AXRow", "AXTitle": "dos"},
                            "win": {"AXRole": "AXWindow"}})
    pin(reader)
    first = element(handle="a", role="AXRow", kind="row", label="uno")
    second = element(handle="b", role="AXRow", kind="row", label="dos", id=2)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("drag #1 #2"), snapshot(NOTES, first, second), "es")

    assert result.status == FAILED and result.detail == "this needs the window in front" and hands.drags == []


def test_a_drag_brings_the_window_forward_when_the_setting_allows_it(enabled, hands):
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update({"a": {"AXRole": "AXRow", "AXTitle": "uno"}, "b": {"AXRole": "AXRow", "AXTitle": "dos"},
                            "win": {"AXRole": "AXWindow"}})
    pin(reader)
    first = element(handle="a", role="AXRow", kind="row", label="uno")
    second = element(handle="b", role="AXRow", kind="row", label="dos", id=2)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("drag #1 #2"), snapshot(NOTES, first, second), "es")

    assert result.status == DONE and hands.drags and "brought to the front for this" in result.detail


def test_a_wheel_scroll_fails_without_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    reader = FakeReader(other=MUSIC)
    pin(reader)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.scroller = FakeScroller()

    result = ex.run(parse_line("scroll down"), snapshot(NOTES), "es")

    assert result.status == FAILED and result.detail == "this needs the window in front" and ex.scroller.pages == []


def test_a_wheel_scroll_brings_the_window_forward_when_the_setting_allows_it(enabled, hands, monkeypatch):
    monkeypatch.setattr(Executor, "_window_frame", lambda self, snap: [0.0, 0.0, 800.0, 600.0])
    reader = FakeReader(other=MUSIC)
    pin(reader)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.scroller = FakeScroller()

    result = ex.run(parse_line("scroll down"), snapshot(NOTES), "es")

    assert result.status == DONE and ex.scroller.pages == ["down"] and hands.glides
    assert "brought to the front for this" in result.detail


def test_a_right_click_fails_without_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    monkeypatch.setattr(executor, "MENU_WAIT_S", 0.0)
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update(live_nodes())
    reader.ax.hit = "b"
    pin(reader)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snapshot(NOTES, element()), "es")

    assert result.status == FAILED and result.detail == "this needs the window in front" and hands.clicks == []


def test_a_double_click_open_fails_without_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update({"row": {"AXRole": "AXRow", "AXTitle": "informe.pdf"}, "win": {"AXRole": "AXWindow"}})
    pin(reader)
    row = element(handle="row", role="AXRow", kind="row", label="informe.pdf", frame=(100.0, 100.0, 300.0, 20.0))

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("open #1"), snapshot(NOTES, row), "es")

    assert result.status == FAILED and result.detail == "this needs the window in front" and hands.clicks == []


def test_the_glide_and_the_ring_are_skipped_when_the_target_is_not_in_front(enabled, hands):
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update(live_nodes())
    pin(reader)
    overlay = SimpleNamespace(ring=hands.ring, note=lambda *a, **k: None, draw=lambda *a, **k: None, erase=lambda: None)

    result = Executor(reader, AllowAll(), input_device=hands, overlay=overlay).run(parse_line("press #1"), snapshot(NOTES, element()), "es")

    assert result.status == DONE and hands.glides == [] and hands.rings == []


# ---- opening --------------------------------------------------------------------------------

class Commands:
    def __init__(self, stdout=""):
        self.calls = []
        self.stdout = stdout

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        return SimpleNamespace(returncode=0, stdout=self.stdout, stderr="")


def test_opening_an_app_does_not_activate_it(enabled, monkeypatch):
    monkeypatch.setattr(executor.apps, "resolve", lambda name: ("/Applications/Maps.app", "exact"))
    monkeypatch.setattr(executor.apps, "is_browser", lambda path: False)
    commands = Commands()
    monkeypatch.setattr(executor.subprocess, "run", commands)
    reader = FakeReader(other=MUSIC)
    pin(reader)

    result = Executor(reader, AllowAll()).run(parse_line('open_app "Maps"'), snapshot(NOTES), "en", wait=False)

    assert result.status == DONE
    assert commands.calls == [["/usr/bin/open", "-g", "-a", "/Applications/Maps.app"]]


def test_opening_with_it_off_takes_the_screen_as_before(monkeypatch):
    monkeypatch.setattr(executor.apps, "resolve", lambda name: ("/Applications/Notes.app", "exact"))
    monkeypatch.setattr(executor.apps, "is_browser", lambda path: False)
    commands = Commands()
    monkeypatch.setattr(executor.subprocess, "run", commands)
    reader = FakeReader(front=NOTES)

    result = Executor(reader, AllowAll()).run(parse_line('open_app "Notes"'), snapshot(NOTES), "en", wait=False)

    assert result.status == DONE
    assert commands.calls == [["/usr/bin/open", "-a", "/Applications/Notes.app"]]


def test_opening_a_folder_does_not_activate_finder(enabled, monkeypatch, tmp_path):
    commands = Commands()
    monkeypatch.setattr(executor.subprocess, "run", commands)
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "Applications"
    folder.mkdir()
    reader = FakeReader(other=MUSIC)
    pin(reader)

    result = Executor(reader, AllowAll()).run(parse_line(f'open_path "{folder}"'), snapshot(NOTES), "en")

    assert result.status == DONE
    assert commands.calls == [["/usr/bin/open", "-g", str(folder)]]


def test_waiting_for_an_app_opened_in_the_background_waits_for_its_window(enabled):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    ex = Executor(reader, AllowAll())

    assert ex.wait_front(NOTES["path"], timeout=0.0) is True      # another app is in front, and that is fine

    del reader.ax.nodes["win"]
    assert ex.wait_front(NOTES["path"], timeout=0.0) is False


def test_a_page_is_opened_in_the_target_browser_window_without_activating_it(enabled, hands, monkeypatch):
    monkeypatch.setattr(executor, "_browser_scripting_kind", lambda path: "chromium")
    commands = Commands(stdout="ok")
    monkeypatch.setattr(executor.subprocess, "run", commands)
    monkeypatch.setattr(executor.vision, "window_numbered", lambda number: [0.0, 33.0, 1200.0, 800.0] if number == 77 else None)
    reader = FakeReader(other=MUSIC)
    pin(reader, record=CHROME, number=77)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.browser = CHROME["path"]

    result = ex.run(parse_line('open_url "https://example.com"'), snapshot(CHROME), "en")

    assert result.status == DONE and result.detail == "same tab"
    assert commands.calls[0][:2] == ["/usr/bin/osascript", "-e"]
    script = commands.calls[0][2]
    assert "if (bounds of w) is {0, 33, 1200, 833}" in script       # found by its place: 77 is not a number the browser knows
    assert "set URL of active tab of (first window whose id is (item 1 of there))" in script
    assert "activate" not in script and "77" not in script


def test_a_page_whose_window_is_gone_is_not_opened_in_another_one(enabled, hands, monkeypatch):
    monkeypatch.setattr(executor, "_browser_scripting_kind", lambda path: "chromium")
    commands = Commands(stdout="no")
    monkeypatch.setattr(executor.subprocess, "run", commands)
    monkeypatch.setattr(executor.vision, "window_numbered", lambda number: [0.0, 33.0, 1200.0, 800.0])
    reader = FakeReader(other=MUSIC)
    pin(reader, record=CHROME, number=77)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.browser = CHROME["path"]

    result = ex.run(parse_line('open_url "https://example.com"'), snapshot(CHROME), "en")

    assert result.status == FAILED and "in its window" in result.detail
    assert len(commands.calls) == 1


# ---- the user's own input -------------------------------------------------------------------

def test_input_in_another_app_does_not_stop_the_command_and_in_the_target_it_does(enabled, quartz):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    stop = StopFlag()
    watcher = TakeoverWatcher(stop)

    with watcher.acting():
        watcher._on_event("key", FakeEvent())
        assert not stop.is_set()

        reader.ax.front_pid = NOTES["pid"]                 # the user is back in the target app
        watcher._on_event("key", FakeEvent())

    assert stop.is_set()


# ---- the target of a live command -----------------------------------------------------------

class FakeExecutor:
    def __init__(self):
        self.stop, self.dry_run, self.browser, self.last_opened = StopFlag(), False, None, None
        self.takeover, self.ran = None, []

    def run(self, action, snap, lang, wait=True):
        line = action.line()
        self.ran.append(line)
        if line.startswith("open_app "):
            self.last_opened = "/Applications/Notes.app"
        return Result(DONE, line)

    def wait_front(self, path, timeout=4.0):
        return True


class FakeSession:
    def __init__(self, reader):
        self.reader, self.brain = reader, object()


class FakeRouter:
    _memory = None

    def __init__(self, table):
        self.table = table

    def parse(self, text, lang, final=False, quiet_ms=0.0, site=None):
        return [Step(*step) for step in self.table.get(text, [])]

    def language(self, text, code):
        return code

    def is_task(self, steps, text, code):
        return False

    def task_like(self, text, code):
        return False


class ClosingExecutor(FakeExecutor):
    def run(self, action, snap, lang, wait=True):
        return Result(FAILED, action.line(), "its window was closed")


def test_a_closed_target_window_reaches_the_report_of_the_command(enabled):
    reader = FakeReader(other=MUSIC, front=FINDER, running=[FINDER, NOTES])
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "finder"}
    reader.ax.nodes["finder"] = {"AXRole": "AXWindow"}
    lc = LiveCommand(FakeSession(reader), ClosingExecutor(),
                     router=FakeRouter({"open notes": [(0, "open", READY, 'open_app "Notes"', "open notes")]}),
                     log=lambda *_: None)

    report = lc.finish("open notes", "en")

    assert report.error == "its window was closed"
    lc.close()


def test_a_result_is_not_clicked_over_another_app(enabled, hands, monkeypatch):
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.front_pid = NOTES["pid"]                     # the command starts in its app
    lc = LiveCommand(FakeSession(reader), FakeExecutor(), router=FakeRouter({}), log=lambda *_: None)
    reader.ax.front_pid = MUSIC["pid"]                     # and the user goes to another one
    monkeypatch.setattr(lc, "_front_url", lambda: "https://example.com")
    monkeypatch.setattr(live_mod, "config", lambda: {"result_press_wait_s": 0.0})
    link = Element(id=1, role="AXLink", kind="link", label="un resultado", frame=[10.0, 10.0, 100.0, 20.0],
                   in_web=True, href="https://example.org")

    lc._press_result(link, snapshot(NOTES, link), "en", True)

    assert hands.clicks == []
    lc.close()


def test_nothing_runs_after_the_opened_app_showed_no_window(enabled):
    reader = FakeReader(other=MUSIC, front=FINDER, running=[FINDER])
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "finder"}
    reader.ax.nodes["finder"] = {"AXRole": "AXWindow"}
    ex = FakeExecutor()
    lc = LiveCommand(FakeSession(reader), ex, router=FakeRouter({}), log=lambda *_: None)
    lc.halted = "the app that was opened did not show a window"

    lc._submit("key cmd+l", "en")
    lc.q.join()
    lc._drain()

    assert ex.ran == [] and lc.results[0].status == "skipped"
    lc.close()


def test_a_command_pins_what_is_in_front_and_then_what_it_opens(enabled):
    reader = FakeReader(other=MUSIC, front=FINDER, running=[FINDER, NOTES])
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "finder"}
    reader.ax.nodes["finder"] = {"AXRole": "AXWindow"}
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "notes"}
    reader.ax.nodes["notes"] = {"AXRole": "AXWindow"}
    lc = LiveCommand(FakeSession(reader), FakeExecutor(),
                     router=FakeRouter({"open notes": [(0, "open", READY, 'open_app "Notes"', "open notes")]}),
                     log=lambda *_: None)

    assert command_target.current().pid == FINDER["pid"]
    lc._submit('open_app "Notes"', "en")
    lc.q.join()
    lc._drain()

    assert command_target.current().pid == NOTES["pid"]
    lc._release()
    assert command_target.current() is None
    lc.close()


def test_show_targets_off_presses_without_the_glide_or_the_ring(enabled, hands, tmp_path):
    from runtime import preferences
    preferences.save(preferences.Preferences(show_targets=False), str(tmp_path / "settings.json"))
    try:
        reader = FakeReader(other=MUSIC)
        reader.ax.nodes.update(live_nodes())
        pin(reader)
        overlay = SimpleNamespace(ring=hands.ring, note=lambda *a, **k: None,
                                  draw=lambda *a, **k: None, erase=lambda: None)

        result = Executor(reader, AllowAll(), input_device=hands, overlay=overlay).run(
            parse_line("press #1"), snapshot(NOTES, element()), "es")

        assert result.status == DONE and hands.glides == [] and hands.rings == []
        assert result.label == "Archivo" and result.app == "Notes"
    finally:
        preferences.reset()


# ---- the front and the pointer given back, and the keys only the system acts on --------------

def test_the_users_app_gets_the_front_back_after_an_action_that_needed_the_window(enabled, hands):
    ex, reader, item = unsupported_button(hands)

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == DONE and reader.ax.front_pid == MUSIC["pid"]


def test_the_pointer_goes_back_where_the_user_left_it_after_the_click(enabled, hands):
    hands.position = (700.0, 400.0)
    ex, reader, item = unsupported_button(hands)

    ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert hands.clicks == [(120.0, 110.0, 1, "left", 0.04, None)]
    assert hands.moves == [(700.0, 400.0)] and hands.position == (700.0, 400.0)


def test_a_pointer_the_users_hand_moved_meanwhile_is_left_where_it_is_with_the_front(enabled, hands):
    hands.position, hands.idle_in_seconds = (700.0, 400.0), 0.0
    ex, reader, item = unsupported_button(hands)

    ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert hands.moves == [] and reader.ax.front_pid == NOTES["pid"]


def test_the_front_is_given_back_when_the_action_that_needed_it_fails(enabled, hands, monkeypatch):
    hands.position = (700.0, 400.0)
    ex, reader, item = unsupported_button(hands)

    def broken_click(x, y, **options):
        Hands.click(hands, x, y)
        raise RuntimeError("the click was refused")

    monkeypatch.setattr(hands, "click", broken_click)

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == FAILED and reader.ax.front_pid == MUSIC["pid"]
    assert hands.position == (700.0, 400.0)


def test_the_front_is_given_back_when_the_action_that_needed_it_is_stopped(enabled, hands, monkeypatch):
    reader = FakeReader(other=MUSIC)
    reader.ax.nodes.update({"a": {"AXRole": "AXRow", "AXTitle": "uno"}, "b": {"AXRole": "AXRow", "AXTitle": "dos"},
                            "win": {"AXRole": "AXWindow"}})
    pin(reader)
    monkeypatch.setattr(hands, "drag", lambda *a, **k: False)
    first = element(handle="a", role="AXRow", kind="row", label="uno")
    second = element(handle="b", role="AXRow", kind="row", label="dos", id=2)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("drag #1 #2"), snapshot(NOTES, first, second), "es")

    assert result.status == executor.STOPPED and reader.ax.front_pid == MUSIC["pid"]


def test_the_front_is_not_taken_back_from_a_third_app_the_user_went_to(enabled, hands, monkeypatch):
    hands.position = (700.0, 400.0)
    ex, reader, item = unsupported_button(hands)
    reader.by_pid[FINDER["pid"]] = FINDER

    def click_then_user_switches(x, y, **options):
        Hands.click(hands, x, y)
        reader.ax.front_pid = FINDER["pid"]
        return True

    monkeypatch.setattr(hands, "click", click_then_user_switches)

    result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")

    assert result.status == DONE and reader.ax.front_pid == FINDER["pid"]
    assert hands.moves == []


def test_each_action_that_needs_the_window_brings_it_forward_and_gives_it_back(enabled, hands):
    ex, reader, item = unsupported_button(hands)

    for _ in range(2):
        result = ex.run(parse_line("press #1"), snapshot(NOTES, item), "es")
        assert result.status == DONE and "brought to the front for this" in result.detail
        assert reader.ax.front_pid == MUSIC["pid"]

    assert [handle for handle, name, value in reader.ax.sets if name == "AXFrontmost"] == [
        f"app{NOTES['pid']}", f"app{MUSIC['pid']}", f"app{NOTES['pid']}", f"app{MUSIC['pid']}"]


def test_a_volume_key_goes_to_the_whole_mac_while_a_target_is_pinned(enabled, monkeypatch):
    sent = []
    monkeypatch.setattr(keys, "media", lambda name, pid=None: sent.append((name, pid)))
    reader = FakeReader(other=MUSIC)
    pin(reader)

    result = Executor(reader, AllowAll()).run(parse_line("key volumeup"), None, "es")

    assert result.status == DONE and sent == [("volumeup", None)]


@pytest.mark.parametrize("name", sorted(keys.MEDIA))
def test_every_media_key_asked_for_one_process_is_posted_for_the_whole_mac(name, monkeypatch):
    sent = []
    monkeypatch.setattr(keys, "media", lambda name, pid=None: sent.append((name, pid)))

    assert keys.press(name, pid=NOTES["pid"]) is True

    assert sent == [(name, None)]


def test_a_media_key_with_no_target_pinned_goes_to_the_whole_mac_as_before(enabled, monkeypatch):
    sent = []
    monkeypatch.setattr(keys, "media", lambda name, pid=None: sent.append((name, pid)))
    reader = FakeReader(other=MUSIC)

    result = Executor(reader, AllowAll()).run(parse_line("key playpause"), None, "es")

    assert result.status == DONE and sent == [("playpause", None)]


def test_an_ordinary_key_still_goes_to_the_pinned_process(enabled, quartz):
    reader = FakeReader(other=MUSIC)
    pin(reader)

    result = Executor(reader, AllowAll()).run(parse_line("key cmd+s"), None, "es")

    assert result.status == DONE and quartz.posted == []
    assert {pid for pid, _ in quartz.posted_to} == {NOTES["pid"]}


def test_a_browser_that_puts_itself_in_front_when_told_to_load_a_page_gives_the_front_back(enabled, hands, monkeypatch):
    monkeypatch.setattr(executor, "_browser_scripting_kind", lambda path: "chromium")
    monkeypatch.setattr(executor.vision, "window_numbered", lambda number: [0.0, 33.0, 1200.0, 800.0])
    reader = FakeReader(other=MUSIC)
    pin(reader, record=CHROME, number=77)

    def loads_and_comes_forward(*args, **kwargs):
        reader.ax.front_pid = CHROME["pid"]
        return Commands(stdout="ok")(*args, **kwargs)

    monkeypatch.setattr(executor.subprocess, "run", loads_and_comes_forward)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.browser = CHROME["path"]

    result = ex.run(parse_line('open_url "https://example.com"'), snapshot(CHROME), "en")

    assert result.status == DONE and "brought to the front for this" in result.detail
    assert reader.ax.front_pid == MUSIC["pid"]


def test_everything_is_selected_and_copied_in_a_window_behind_without_a_shortcut(enabled, monkeypatch):
    pressed, kept = [], []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    monkeypatch.setattr(executor.clipboard, "set", lambda text: kept.append(text) or True)
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "field"
    reader.ax.nodes["field"] = {"AXRole": "AXTextArea", "AXValue": "copia de fondo", "AXSelectedText": "", "AXWindow": "win"}
    ex = Executor(reader, AllowAll())

    selected = ex.run(parse_line("select all"), snapshot(NOTES), "en")
    reader.ax.nodes["field"]["AXSelectedText"] = "copia de fondo"
    copied = ex.run(parse_line("copy"), snapshot(NOTES), "en")

    assert selected.status == DONE and ("field", "AXSelectedTextRange", (0, 14)) in reader.ax.sets
    assert copied.status == DONE and kept == ["copia de fondo"]
    assert pressed == []


def test_the_focus_of_another_window_of_the_same_app_is_not_acted_on(enabled, hands, monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "other-field"
    reader.ax.nodes["other-field"] = {"AXRole": "AXTextArea", "AXValue": "otra ventana", "AXSelectedText": "",
                                      "AXWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 99}
    ex = Executor(reader, AllowAll(), input_device=hands)

    selected = ex.run(parse_line("select all"), snapshot(NOTES), "en")

    assert selected.status == DONE and pressed == ["cmd+a"]          # the pinned window is brought forward
    assert not [change for change in reader.ax.sets if change[0] == "other-field"]


def test_select_all_in_another_window_needs_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "other-field"
    reader.ax.nodes["other-field"] = {"AXRole": "AXTextArea", "AXValue": "otra ventana", "AXSelectedText": "",
                                      "AXWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 99}
    ex = Executor(reader, AllowAll(), input_device=hands)

    result = ex.run(parse_line("select all"), snapshot(NOTES), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.front_pid == MUSIC["pid"]


def test_copy_in_another_window_needs_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "other-field"
    reader.ax.nodes["other-field"] = {"AXRole": "AXTextArea", "AXValue": "otra ventana", "AXSelectedText": "",
                                      "AXWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 99}
    ex = Executor(reader, AllowAll(), input_device=hands)

    result = ex.run(parse_line("copy"), snapshot(NOTES), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.front_pid == MUSIC["pid"]


def test_select_all_in_another_window_gives_the_front_back_after_bringing_it_forward(enabled, hands, monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedUIElement"] = "other-field"
    reader.ax.nodes["other-field"] = {"AXRole": "AXTextArea", "AXValue": "otra ventana", "AXSelectedText": "",
                                      "AXWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 99}

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("select all"), snapshot(NOTES), "en")

    assert result.status == DONE and pressed == ["cmd+a"] and reader.ax.front_pid == MUSIC["pid"]
    assert "brought to the front for this" in result.detail


def another_window_of_the_target_app_in_front(reader):
    """The target's app is in front, but with another of its windows: the target window is behind."""
    reader.ax.front_pid = NOTES["pid"]
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "other", "AXMainWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}


def raise_the_pinned_window(reader):
    """What bring_forward would do: make the target window the app's front one."""
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "win"
    reader.ax.front_pid = NOTES["pid"]
    return True


def test_select_all_in_another_window_of_the_same_app_does_not_leave_it_in_front(enabled, hands, monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    monkeypatch.setattr(command_target.Target, "bring_forward", lambda self, reader, timeout=1.0: raise_the_pinned_window(reader))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    another_window_of_the_target_app_in_front(reader)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("select all"), snapshot(NOTES), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] == "other"


def test_copy_in_another_window_of_the_same_app_does_not_leave_it_in_front(enabled, hands, monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    monkeypatch.setattr(command_target.Target, "bring_forward", lambda self, reader, timeout=1.0: raise_the_pinned_window(reader))
    reader = FakeReader(other=MUSIC)
    pin(reader)
    another_window_of_the_target_app_in_front(reader)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("copy"), snapshot(NOTES), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] == "other"


def test_the_app_a_command_already_works_in_behind_is_not_opened_again(enabled, monkeypatch):
    launched = []
    monkeypatch.setattr(executor.subprocess, "run", lambda argv, *a, **k: launched.append(argv) or Commands(stdout="")(argv, *a, **k))
    monkeypatch.setattr(executor.apps, "resolve", lambda name: (NOTES["path"], "exact"))
    monkeypatch.setattr(executor.apps, "is_browser", lambda path: False)
    reader = FakeReader(other=MUSIC)
    pin(reader)
    ex = Executor(reader, AllowAll())

    result = ex.run(parse_line(f'open_app "{NOTES["name"]}"'), snapshot(NOTES), "en")

    assert result.status == DONE and "already open" in result.detail
    assert launched == []


def page_with_a_menu_open(reader, title: str) -> Snapshot:
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "item"}
    reader.ax.nodes["item"] = {"AXRole": "AXMenuItem", "AXTitle": title, "AXParent": "list"}
    reader.ax.nodes["list"] = {"AXRole": "AXGroup", "AXParent": "web"}
    reader.ax.nodes["web"] = {"AXRole": "AXWebArea"}
    return snapshot(CHROME, element(handle="opener", label="Actions", in_web=True))


def test_enter_on_an_item_of_a_menu_a_page_draws_is_judged_by_that_item_though_the_read_does_not_list_it(monkeypatch):
    from runtime.safety import DenyAll
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)

    harmless = Executor(reader, DenyAll()).run(parse_line("key enter"), page_with_a_menu_open(reader, "Action 3"), "en")
    deleting = Executor(reader, DenyAll()).run(parse_line("key enter"), page_with_a_menu_open(reader, "Delete account"), "en")

    assert harmless.status == DONE and pressed == ["enter"]
    assert deleting.status == "refused"


def test_enter_is_not_pressed_when_the_focus_moved_before_the_key(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "elsewhere"}
    reader.ax.nodes["item"] = {"AXRole": "AXMenuItem", "AXTitle": "Action 3", "AXFocused": False, "AXParent": "web"}
    reader.ax.nodes["web"] = {"AXRole": "AXWebArea"}
    screen = snapshot(CHROME, element(handle="item", role="AXMenuItem", kind="menu", label="Action 3",
                                      in_web=True, focused=True))

    result = Executor(reader, AllowAll()).run(parse_line("key enter"), screen, "en")

    assert result.status == STALE and pressed == []


class MovingFocus(Confirmer):
    """Answers yes, but while the question is up the keyboard focus moves on."""

    def __init__(self, reader):
        self.reader = reader

    def ask(self, question, risk, lang_code):
        self.reader.ax.nodes["item"]["AXFocused"] = False
        self.reader.ax.nodes[f"app{CHROME['pid']}"]["AXFocusedUIElement"] = "elsewhere"
        return True


def test_enter_is_not_pressed_when_the_focus_moves_while_the_question_is_asked(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)

    result = Executor(reader, MovingFocus(reader)).run(
        parse_line("key enter"), page_with_a_menu_open(reader, "Delete account"), "en")

    assert result.status == STALE and pressed == []


def test_enter_is_not_pressed_when_the_judged_control_does_not_say_it_is_focused(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "elsewhere"}
    reader.ax.nodes["item"] = {"AXRole": "AXMenuItem", "AXTitle": "Action 3"}
    reader.ax.nodes["elsewhere"] = {"AXRole": "AXButton", "AXTitle": "Send"}
    screen = snapshot(CHROME, element(handle="item", role="AXMenuItem", kind="menu",
                                      label="Action 3", in_web=True, focused=True))

    result = Executor(reader, AllowAll()).run(parse_line("key enter"), screen, "en")

    assert result.status == STALE and pressed == []


class SayingYes(Confirmer):
    """Answers yes, keeping the question it was asked."""

    def __init__(self):
        self.asked = []

    def ask(self, question, risk, lang_code):
        self.asked.append(question)
        return True


def test_enter_on_a_focused_field_whose_only_text_is_its_value_is_still_the_same_control(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "field"}
    reader.ax.nodes["field"] = {"AXRole": "AXTextArea", "AXValue": "hola", "AXParent": "web"}
    reader.ax.nodes["web"] = {"AXRole": "AXWebArea"}
    screen = snapshot(CHROME, element(handle="opener", role="AXTextArea", kind="textarea",
                                      label="Composer", in_web=True))
    confirmer = SayingYes()

    result = Executor(reader, confirmer).run(parse_line("key enter"), screen, "en")

    assert result.status == DONE and pressed == ["enter"]
    assert len(confirmer.asked) == 1


def test_enter_in_a_page_with_no_control_known_to_have_the_keyboard_is_still_asked_about(monkeypatch):
    from runtime.safety import DenyAll
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: None)
    reader = FakeReader(front=CHROME)

    result = Executor(reader, DenyAll()).run(parse_line("key enter"), snapshot(CHROME, element(handle="opener", label="Actions", in_web=True)), "en")

    assert result.status == "refused"


def test_enter_is_pressed_when_the_focused_control_reports_focus_as_one(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    screen = page_with_a_menu_open(reader, "Action 3")
    reader.ax.nodes["item"]["AXFocused"] = 1

    result = Executor(reader, AllowAll()).run(parse_line("key enter"), screen, "en")

    assert result.status == DONE and pressed == ["enter"]


def test_enter_is_pressed_when_the_control_says_no_focus_but_the_system_names_it(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    screen = page_with_a_menu_open(reader, "Action 3")
    reader.ax.nodes["item"]["AXFocused"] = 0

    result = Executor(reader, AllowAll()).run(parse_line("key enter"), screen, "en")

    assert result.status == DONE and pressed == ["enter"]


def test_enter_on_a_focused_control_with_no_name_of_its_own_is_still_asked_about(monkeypatch):
    from runtime.safety import DenyAll
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "unnamed"}
    reader.ax.nodes["unnamed"] = {"AXRole": "AXButton", "AXParent": "web"}
    reader.ax.nodes["web"] = {"AXRole": "AXWebArea"}

    result = Executor(reader, DenyAll()).run(
        parse_line("key enter"), snapshot(CHROME, element(handle="opener", label="Actions", in_web=True)), "en")

    assert result.status == "refused" and pressed == []


def test_enter_on_a_secure_field_found_by_its_focus_is_not_reported_as_newly_secure(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(front=CHROME)
    reader.ax.nodes[f"app{CHROME['pid']}"] = {"AXFocusedUIElement": "pw"}
    reader.ax.nodes["pw"] = {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password",
                             "AXParent": "web"}
    reader.ax.nodes["web"] = {"AXRole": "AXWebArea"}

    result = Executor(reader, AllowAll()).run(
        parse_line("key enter"), snapshot(CHROME, element(handle="opener", label="Actions", in_web=True)), "en")

    assert result.status == DONE and pressed == ["enter"]


# ---- an app whose input goes through the hardware's level -----------------------------------

MIRROR = {"name": "iPhone Mirroring", "bundle_id": "com.apple.ScreenContinuity", "pid": 71,
          "path": "/System/Applications/iPhone Mirroring.app"}


def test_a_key_for_a_hardware_input_app_behind_needs_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader, record=MIRROR)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("key cmd+l"), snapshot(MIRROR), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.front_pid == MUSIC["pid"]


def test_a_key_for_a_hardware_input_app_behind_brings_it_forward_for_that_action(enabled, hands, monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader, record=MIRROR)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("key cmd+l"), snapshot(MIRROR), "en")

    assert result.status == DONE and pressed == ["cmd+l"]
    assert "brought to the front for this" in result.detail and reader.ax.front_pid == MUSIC["pid"]


def test_typed_text_to_a_hardware_input_app_behind_needs_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    typed = []
    monkeypatch.setattr(keys, "type_text", lambda text, **k: typed.append(text) or True)
    reader = FakeReader(other=MUSIC)
    pin(reader, record=MIRROR)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line('type "hola"'), snapshot(MIRROR), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert typed == [] and reader.ax.front_pid == MUSIC["pid"]


def test_a_shortcut_for_a_hardware_input_app_behind_needs_the_window_in_front(enabled, hands, monkeypatch):
    monkeypatch.setattr(command_target, "brings_window_forward", lambda: False)
    pressed = []
    monkeypatch.setattr(keys, "press", lambda combo, *a, **k: pressed.append(combo))
    reader = FakeReader(other=MUSIC)
    pin(reader, record=MIRROR)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("back"), snapshot(MIRROR), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert pressed == [] and reader.ax.front_pid == MUSIC["pid"]
