from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import host, preferences, wire
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Executor
from runtime.overlaybridge import OverlayBridge
from runtime.safety import AllowAll

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}


class FakeAS:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.effect: Callable[[str, str], None] | None = None
        self.performed: list[tuple[str, str]] = []

    def AXUIElementPerformAction(self, handle: str, action: str) -> int:
        self.performed.append((handle, action))
        if self.effect is not None:
            self.effect(handle, action)
        return 0

    def AXUIElementCopyActionNames(self, handle: str, _: object) -> tuple[int, list[str]]:
        return 0, []


class FakeAX:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, object]] = {}
        self.AS = FakeAS(self.nodes)

    def attr_raw(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: str, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: str, name: str, value: object) -> int:
        self.nodes.setdefault(handle, {})[name] = value
        if name == "AXSelectedText":
            self.nodes[handle]["AXValue"] = value
            self.nodes[handle]["AXSelectedText"] = ""
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{int(pid)}"

    def pid_of(self, handle: object) -> int | None:
        if isinstance(handle, str) and handle.startswith("app") and handle[3:].isdigit():
            return int(handle[3:])
        return None

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        return None


class FakeReader:
    def __init__(self) -> None:
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (NOTES, MUSIC)}
        self.front_pid = NOTES["pid"]

    def actual_front(self) -> dict[str, object]:
        return dict(self.records[self.front_pid])

    def front(self) -> dict[str, object]:
        return dict(command_target.pinned_front(self) or self.actual_front())

    def running_apps(self) -> list[dict[str, object]]:
        return list(self.records.values())

    def pump(self, seconds: float = 0.05) -> None:
        return None


class RecordingInput:
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float, int, str, float, object]] = []
        self.glides: list[tuple[float, float, int, object]] = []
        self.drags: list[tuple[float, float, float, float, object]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count, button, settle_s, should_stop))
        return should_stop is None or not should_stop()

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2, should_stop))
        return should_stop is None or not should_stop()

    def pointer_position(self) -> tuple[float, float]:
        return (0.0, 0.0)


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


@pytest.fixture(autouse=True)
def isolated_state() -> None:
    host.set_host(SimpleNamespace(
        guards=FakeGuards(),
        clipboard=SimpleNamespace(get=lambda: None, set=lambda text: True, change_count=lambda: 0),
    ))
    command_target.clear()
    preferences.reset()
    yield
    host.set_host(None)
    command_target.clear()
    preferences.reset()


def behind() -> FakeReader:
    reader = FakeReader()
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin(reader) is not None
    reader.front_pid = MUSIC["pid"]
    return reader


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(NOTES), elements=list(elements))


def test_background_typing_emits_the_target_cursor_when_delivery_succeeds() -> None:
    reader = behind()
    reader.ax.nodes["field"] = {"AXRole": "AXTextField", "AXTitle": "Nota", "AXValue": ""}
    field = Element(id=1, role="AXTextField", kind="textfield", label="Nota",
                    frame=[100.0, 100.0, 200.0, 30.0], handle="field")
    recording = RecordingInput()
    sent: list[object] = []
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=OverlayBridge(sent.append))
    executor.pid_events = SimpleNamespace(press=lambda *args: True, type_text=lambda *args: True,
                                          click=lambda *args: True, wheel=lambda *args: True,
                                          screen_height=lambda: 1000.0)

    result = executor.run(parse_line('type #1 "hola"'), snapshot(field), "en")

    ring = wire.Overlay("ring", frame=(100.0, 100.0, 200.0, 30.0), label="Nota", ms=1200.0)
    assert result.status == DONE and result.verified
    assert sent == [ring]
    assert recording.clicks == [] and recording.glides == []


def test_targeted_background_scroll_emits_the_target_cursor_when_delivery_succeeds() -> None:
    reader = behind()
    reader.ax.nodes["button"] = {"AXRole": "AXButton", "AXTitle": "Archivo",
                                 "AXPosition": [100.0, 100.0], "AXSize": [40.0, 20.0]}
    target = Element(id=1, role="AXButton", kind="button", label="Archivo",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="button")
    recording = RecordingInput()
    sent: list[object] = []
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=OverlayBridge(sent.append))
    executor.pid_events = SimpleNamespace(press=lambda *args: True, type_text=lambda *args: True,
                                          click=lambda *args: True, wheel=lambda *args: True,
                                          screen_height=lambda: 1000.0)
    reader.ax.AS.effect = lambda handle, action: reader.ax.nodes[handle].update(AXPosition=[100.0, 140.0])

    result = executor.run(parse_line("scroll #1"), snapshot(target), "en")

    assert result.status == DONE and "via ax-scroll" in result.detail
    assert sent == [wire.Overlay("ring", frame=(100.0, 100.0, 40.0, 20.0), label="Archivo", ms=1200.0)]
    assert recording.clicks == [] and recording.glides == []
