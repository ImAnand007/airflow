"""A pinned app whose window edits a name in place, and a quiet executor over it: the fakes the
name-field tests pass through the real interfaces."""
from contextlib import nullcontext

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import Executor
from runtime.safety import AllowAll, DenyAll

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51,
         "path": "/System/Applications/Music.app"}
NAME, FIELD = "nueva carpeta", "name"


class FakeAS:
    def __init__(self):
        self.actions = {}
        self.performed = []
        self.problem = 0

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        return -25205, None

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        return self.problem


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.ignored = set()
        self.AS = FakeAS()
        self.front_pid = 0

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name in self.ignored:
            return 0
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid):
        return f"app{int(pid)}"


class FakeReader:
    def __init__(self):
        self.sent = []
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (FINDER, MUSIC)}
        self.ax.front_pid = FINDER["pid"]

    def actual_front(self):
        return self.records.get(self.ax.front_pid, MUSIC)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()


class Quiet(Executor):
    def __init__(self, reader: FakeReader, confirmer: AllowAll | DenyAll, takeover=None) -> None:
        super().__init__(reader, confirmer, dry_run=True, takeover=takeover)
        self.dry_run = False

    def _opens_in_background(self) -> bool:
        return command_target.current() is not None

    def _type_text(self, text: str) -> bool:
        self.reader.sent.append(("type", text))
        return True

    def _press(self, combo: str) -> bool:
        self.reader.sent.append(("press", combo))
        return True

    @staticmethod
    def _secure() -> bool:
        return False


class QuietAndSecure(Quiet):
    @staticmethod
    def _secure() -> bool:
        return True


class WatchingTakeover:
    def __init__(self):
        self.calls = 0

    def acting(self):
        self.calls += 1
        return nullcontext()


def a_name_field(reader, actions=("AXConfirm", "AXCancel"), handle=FIELD, window="win", value="sin título"):
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = handle
    reader.ax.nodes[handle] = {"AXRole": "AXTextField", "AXValue": value, "AXWindow": window, "AXParent": "cell"}
    reader.ax.nodes["cell"] = {"AXRole": "AXCell"}
    reader.ax.AS.actions[handle] = list(actions)


def page():
    return Snapshot(app=dict(FINDER), elements=[])


def type_the_name(reader, executor_type=Quiet):
    return executor_type(reader, AllowAll()).run(parse_line(f'type "{NAME}"'), page(), "es")
