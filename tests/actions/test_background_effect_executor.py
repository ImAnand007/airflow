from types import SimpleNamespace

import pytest

from runtime import host, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.effects import Effect
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}


class StubbornAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.AS = self

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, []

    def AXUIElementPerformAction(self, handle, action):
        return 0

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        return -25205, None

    def app_element(self, pid):
        return f"app{pid}"

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    attr = attr_raw

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name == "AXFocused":
            self.nodes.setdefault(handle, {})[name] = value
        return 0


class Reader:
    def __init__(self):
        self.ax = StubbornAX()
        self.records = {record["pid"]: record for record in (NOTES, MUSIC)}
        self.ax.nodes["app41"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
        self.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
        self.ax.nodes["app51"] = {"AXFocusedWindow": "music"}
        self.ax.nodes["music"] = {"AXRole": "AXWindow", "AXWindowNumber": 88}
        self.ax.nodes["f"] = {"AXRole": "AXTextField", "AXValue": "mundo", "AXSelectedText": ""}
        self.front_pid = NOTES["pid"]

    def actual_front(self):
        return self.records[self.front_pid]

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self):
        return list(self.records.values())

    def pump(self, seconds):
        return None


class Hands:
    def pointer_position(self):
        return 0.0, 0.0

    def glide_to(self, x, y, ms=180, should_stop=None):
        return True

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        return True


class Events:
    def __init__(self):
        self.typed = []

    def type_text(self, text, pid):
        self.typed.append((text, pid))
        return True

    def press(self, combo, pid):
        return True

    def click(self, x, y, pid, count=1, button="left"):
        return True

    def wheel(self, dy, pid):
        return True

    def screen_height(self):
        return 1000.0


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


class Guards:
    def secure_input_active(self):
        return False


@pytest.fixture(autouse=True)
def quiet(tmp_path):
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    host.set_host(SimpleNamespace(guards=Guards()))
    try:
        yield
    finally:
        host.set_host(None)
        preferences.reset()


def test_a_type_whose_field_already_holds_the_text_is_not_verified_by_the_executor():
    reader = Reader()
    assert command_target.pin(reader) is not None
    reader.front_pid = MUSIC["pid"]
    events = Events()
    ex = Executor(reader, AllowAll(), input_device=Hands())
    ex.pid_events = events
    field = Element(id=1, role="AXTextField", kind="textfield", label="", frame=[10.0, 10.0, 200.0, 20.0],
                    handle="f")
    snapshot = Snapshot(app=dict(NOTES), elements=[field])

    result = ex.run(parse_line('type #1 "mundo"'), snapshot, "en")

    assert result.status == DONE and not result.verified, result.detail
    assert result.effect is Effect.UNCHANGED
    assert events.typed == []
