from contextlib import AbstractContextManager, nullcontext

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import Executor
from runtime.result import Result
from runtime.safety import AllowAll, DenyAll

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51,
         "path": "/System/Applications/Music.app"}
NAME, FIELD = "nueva carpeta", "name"


class FakeAS:
    def __init__(self) -> None:
        self.actions: dict[object, list[str]] = {}
        self.performed: list[tuple[object, str]] = []
        self.problem = 0

    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle: object, name: str, output: None) -> tuple[int, None]:
        return -25205, None

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        self.performed.append((handle, action))
        return self.problem


class FakeAX:
    def __init__(self) -> None:
        self.nodes: dict[object, dict[str, object]] = {}
        self.sets: list[tuple[object, str, object]] = []
        self.ignored: set[str] = set()
        self.AS = FakeAS()
        self.front_pid = 0

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        if name in self.ignored:
            return 0
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{int(pid)}"


class FakeReader:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (FINDER, MUSIC)}
        self.ax.front_pid = FINDER["pid"]

    def actual_front(self) -> dict:
        return self.records.get(self.ax.front_pid, MUSIC)

    def front(self) -> dict:
        return command_target.pinned_front(self) or self.actual_front()


class Quiet(Executor):
    def __init__(self, reader: FakeReader, confirmer: AllowAll | DenyAll, takeover: object | None = None) -> None:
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
    def __init__(self) -> None:
        self.calls = 0

    def acting(self) -> AbstractContextManager[None]:
        self.calls += 1
        return nullcontext()


def a_name_field(reader: FakeReader, actions: tuple[str, ...] = ("AXConfirm", "AXCancel"),
                 handle: object = FIELD, window: str = "win", value: str = "sin título") -> None:
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = handle
    reader.ax.nodes[handle] = {"AXRole": "AXTextField", "AXValue": value, "AXWindow": window,
                               "AXParent": "cell", "AXSelectedText": value}
    reader.ax.nodes["cell"] = {"AXRole": "AXCell", "AXTitle": NAME}
    reader.ax.AS.actions[handle] = list(actions)


def page() -> Snapshot:
    return Snapshot(app=dict(FINDER), elements=[])


def read() -> Snapshot:
    """The window as a read has it while an item is being named in place: the outline and its rows,
    the cell that holds the editor. The editor itself is the app's own focused element, read live,
    so the read never carries it as an element."""
    return Snapshot(app=dict(FINDER), elements=[
        Element(id=1, role="AXOutline", kind="outline", label="Documentos"),
        Element(id=2, role="AXRow", kind="row", label="Escritorio"),
        Element(id=3, role="AXRow", kind="row", label=NAME),
        Element(id=4, role="AXCell", kind="cell", label=NAME, handle="cell", focused=True),
    ])


def type_the_name(reader: FakeReader, executor_type: type[Quiet] = Quiet) -> Result:
    return executor_type(reader, AllowAll()).run(parse_line(f'type "{NAME}"'), page(), "es")
