from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import host, pointwords, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result, STALE, Executor
from runtime.safety import AllowAll

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7, "path": "/Applications/App.app"}
OTHER = {"name": "Other", "bundle_id": "com.example.other", "pid": 8, "path": "/Applications/Other.app"}


class FakeAS:
    def __init__(self, actions: dict[str, list[str]] | None = None) -> None:
        self.actions = actions or {}
        self.performed: list[tuple[str, str]] = []

    def AXUIElementPerformAction(self, handle: str, action: str) -> int:
        self.performed.append((handle, action))
        return 0

    def AXUIElementCopyActionNames(self, handle: str, _: object) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS()
        self.sets: list[tuple[str, str, object]] = []
        self.hit: object | None = None
        self.refuse_focus = False

    def attr_raw(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: str, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: str, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        if name == "AXFocused" and self.refuse_focus:
            return -25205
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        return self.hit


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.ax = FakeAX(nodes)
        self.app = dict(APP)

    def front(self) -> dict[str, object]:
        return dict(self.app)

    def pump(self, seconds: float = 0.05) -> None:
        return None


class RecordingInput:
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float, int, str, float, object]] = []
        self.glides: list[tuple[float, float, int, object]] = []
        self.drags: list[tuple[float, float, float, float, object]] = []
        self.on_glide: Callable[[], None] | None = None

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count, button, settle_s, should_stop))
        return should_stop is None or not should_stop()

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        if self.on_glide is not None:
            self.on_glide()
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2, should_stop))
        return should_stop is None or not should_stop()

    def pointer_position(self) -> tuple[float, float]:
        return (0.0, 0.0)


class VirtualOverlay:
    has_virtual_cursor = True

    def __init__(self) -> None:
        self.rings: list[tuple[list[float], str]] = []
        self.cleared = 0
        self.on_ring: Callable[[], None] | None = None

    def ring(self, frame: list[float], label: str = "") -> None:
        self.rings.append((list(frame), label))
        if self.on_ring is not None:
            self.on_ring()

    def clear(self) -> None:
        self.cleared += 1


class RingOnlyOverlay:
    def __init__(self) -> None:
        self.rings: list[tuple[list[float], str]] = []
        self.cleared = 0

    def ring(self, frame: list[float], label: str = "") -> None:
        self.rings.append((list(frame), label))

    def clear(self) -> None:
        self.cleared += 1


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


@pytest.fixture(autouse=True)
def isolated_state() -> None:
    host.set_host(SimpleNamespace(guards=FakeGuards(), clipboard=SimpleNamespace(
        get=lambda: None, set=lambda text: True, change_count=lambda: 0)))
    command_target.clear()
    preferences.reset()
    yield
    host.set_host(None)
    command_target.clear()
    preferences.reset()


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def button(identifier: int = 1, label: str = "Board", handle: str = "board") -> Element:
    return Element(id=identifier, role="AXButton", kind="button", label=label,
                   frame=[100.0, 100.0, 40.0, 20.0], handle=handle)


def test_a_double_click_rechecks_the_target_after_the_physical_glide() -> None:
    target = Element(id=1, role="AXRow", kind="row", label="file.txt",
                     frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt"}})
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["row"].update(AXTitle="other.txt")

    result = executor.run(parse_line("open #1"), snapshot(target), "en")

    assert result.status == STALE
    assert recording.glides and recording.clicks == []


def test_a_pixel_press_rechecks_the_seen_target_after_the_physical_glide() -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Board",
                     frame=[100.0, 100.0, 40.0, 20.0], seen=True)
    words = {"value": "Board"}

    def read_point(*_args: object) -> pointwords.Under:
        return pointwords.Under(readable=True, inside=True, words=words["value"], name="")

    reader = FakeReader({})
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay, read_point=read_point)
    recording.on_glide = lambda: words.update(value="Other")

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == STALE
    assert recording.glides and recording.clicks == []


def test_focus_fallback_rechecks_the_target_after_the_physical_glide() -> None:
    field = Element(id=1, role="AXTextField", kind="textfield", label="Nota",
                    frame=[100.0, 100.0, 200.0, 30.0], handle="field")
    reader = FakeReader({"field": {"AXRole": "AXTextField", "AXTitle": "Nota", "AXValue": ""}})
    reader.ax.refuse_focus = True
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["field"].update(AXTitle="Otra")

    result = executor.run(parse_line('type #1 "hola"'), snapshot(field), "en")

    assert result.status == STALE
    assert recording.glides and recording.clicks == []


class QuietMenuExecutor(Executor):
    def _read_open_menu(self, a, *_args: object) -> Result:
        return Result(DONE, a.line())


def test_menu_fallback_rechecks_the_target_after_the_physical_glide() -> None:
    target = button(label="Botón", handle="menu")
    reader = FakeReader({"menu": {"AXRole": "AXButton", "AXTitle": "Botón"}})
    reader.ax.hit = "menu"
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = QuietMenuExecutor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["menu"].update(AXTitle="Otra")

    result = executor.run(parse_line("menu #1"), snapshot(target), "en")

    assert result.status == STALE
    assert recording.glides and recording.clicks == []


def test_a_drag_rechecks_the_destination_after_the_physical_glide() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    reader = FakeReader({
        "source": {"AXRole": "AXButton", "AXTitle": "uno"},
        "target": {"AXRole": "AXButton", "AXTitle": "dos"},
    })
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["target"].update(AXTitle="otra")

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == STALE
    assert recording.glides and recording.drags == []


def test_a_drag_rechecks_the_front_app_after_the_physical_glide() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    reader = FakeReader({
        "source": {"AXRole": "AXButton", "AXTitle": "uno"},
        "target": {"AXRole": "AXButton", "AXTitle": "dos"},
    })
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.app.update(OTHER)

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == STALE
    assert recording.glides and recording.drags == []


def test_a_ring_only_overlay_still_glides_the_physical_pointer() -> None:
    target = button()
    reader = FakeReader({"board": {"AXRole": "AXButton", "AXTitle": "Board"}})
    recording = RecordingInput()
    overlay = RingOnlyOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert overlay.rings == [([100.0, 100.0, 40.0, 20.0], "Board")]
    assert [(x, y) for x, y, ms, should_stop in recording.glides] == [(120.0, 110.0)]
    assert reader.ax.AS.performed == [("board", "AXPress")]
