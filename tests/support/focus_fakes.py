from types import SimpleNamespace
from typing import Any

from runtime import target as command_target
from runtime.executor import Executor
from runtime.safety import AllowAll

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61,
          "path": "/Applications/Google Chrome.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
USER, TARGET = 51, 41
NAME = "nueva carpeta"


class FakeAS:
    def __init__(self) -> None:
        self.performed = []
        self.press_error = 0
        self.actions = {}

    def AXUIElementPerformAction(self, handle, name) -> int:
        self.performed.append((handle, name))
        return self.press_error if name == "AXPress" else 0

    def AXUIElementCopyActionNames(self, handle, _) -> tuple[int, list]:
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle, _name, _output) -> tuple[int, None]:
        return -25205, None


class FakeAX:
    def __init__(self) -> None:
        self.nodes = {}
        self.AS = FakeAS()
        self.sets = []
        self.hit = None
        self.front_pid = 0
        self.unknown_front = False

    def attr_raw(self, handle, name) -> Any:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name) -> Any:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names) -> dict:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value) -> int:
        self.sets.append((handle, name, value))
        if name == "AXFrontmost" and self._pid_of(handle) is not None:
            self.front_pid = self._pid_of(handle)
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid) -> str:
        return f"app{int(pid)}"

    def element_at(self, pid, x, y) -> object:
        return self.hit

    @staticmethod
    def _pid_of(handle) -> int | None:
        if isinstance(handle, str) and handle.startswith("app") and handle[3:].isdigit():
            return int(handle[3:])
        return None


class FakeReader:
    def __init__(self, other: dict = MUSIC) -> None:
        self.other = other
        self.by_pid = {other["pid"]: other}
        self.ax = FakeAX()
        self.ax.front_pid = other["pid"]

    def actual_front(self) -> dict | None:
        if self.ax.unknown_front:
            return None
        return self.by_pid.get(self.ax.front_pid, self.other)

    def front(self) -> dict | None:
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self) -> list[dict]:
        return list(self.by_pid.values())

    def pump(self, seconds) -> None:
        return None


class Hands:
    def __init__(self) -> None:
        self.clicks = []
        self.glides = []
        self.moves = []
        self.position = (300.0, 200.0)
        self.idle_in_seconds = 60.0
        self.after_click = None

    def pointer_position(self) -> tuple[float, float]:
        return self.position

    def pointer_idle_seconds(self) -> float:
        return self.idle_in_seconds

    def move_pointer(self, x, y) -> None:
        self.moves.append((x, y))
        self.position = (x, y)

    def glide_to(self, x: float, y: float, ms: int = 180, should_stop=None) -> bool:
        self.glides.append((x, y))
        self.position = (x, y)
        return True

    def click(self, x: float, y: float) -> bool:
        self.clicks.append((x, y))
        self.position = (x, y)
        if self.after_click is not None:
            self.after_click()
        return True


class Quiet(Executor):
    @staticmethod
    def _secure() -> bool:
        return False

    def _click_verified(self, x: float, y: float) -> None:
        self._background_pointer.click(x, y)

    def __init__(self, reader: FakeReader, hands: Hands) -> None:
        super().__init__(reader, AllowAll(), dry_run=True, input_device=hands)
        self.dry_run = False
        self._background_pointer = hands
        self.sent = []

    def _opens_in_background(self) -> bool:
        return command_target.current() is not None

    def _type_text(self, text: str) -> bool:
        self.sent.append(("type", text))
        return True

    def _press(self, combo: str) -> bool:
        self.sent.append(("press", combo))
        return True


class Browser(Quiet):
    def __init__(self, reader: FakeReader, hands: Hands) -> None:
        super().__init__(reader, hands)
        self.browser = CHROME["path"]
        self.navigations = 0

    def _opens_in_background(self) -> bool:
        return True

    def _navigate_in_window(self, pinned, url) -> str:
        self.navigations += 1
        return "same tab"

    def _wait_for_background_load(self, pinned) -> None:
        self.reader.ax.front_pid = CHROME["pid"]
        self.reader.ax.nodes[f"app{CHROME['pid']}"]["AXFocusedWindow"] = "other"
        self.reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow",
                                           "AXWindowNumber": 78}


class Refusing:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.ax = SimpleNamespace(app_element=lambda pid: pid, set_attr=self.set_attr)

    def set_attr(self, element, name, value) -> int:
        raise RuntimeError("the app is gone")

    def actual_front(self) -> dict | None:
        return {"pid": self.pid}

    def pump(self, seconds) -> None:
        return None
