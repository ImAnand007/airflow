from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime import host, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STOPPED, Executor
from runtime.safety import AllowAll

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}
FRAME = [100.0, 100.0, 600.0, 400.0]
SECOND_FRAME = [200.0, 250.0, 120.0, 44.0]


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[str, str]] = []

    def AXUIElementPerformAction(self, handle: str, action: str) -> int:
        self.performed.append((handle, action))
        return 0

    def AXUIElementCopyActionNames(self, handle: str, _: object) -> tuple[int, list[str]]:
        return 0, []


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.sets: list[tuple[str, str, object]] = []
        self.AS = FakeAS()

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr_raw(self, handle: str, name: str) -> object:
        return self.attr(handle, name)

    def set_attr(self, handle: str, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]] | None = None) -> None:
        self.ax = FakeAX(nodes or {})
        self.pumps = 0

    def front(self) -> dict[str, object]:
        return dict(APP)

    def pump(self, seconds: float = 0.05) -> None:
        self.pumps += 1


class RecordingInput:
    def __init__(self, position: tuple[float, float] = (0.0, 0.0)) -> None:
        self.clicks: list[tuple[float, float, int, str, float, object]] = []
        self.glides: list[tuple[float, float, int, object]] = []
        self.drags: list[tuple[float, float, float, float, object]] = []
        self.position = position
        self.cancel_on_glide: Callable[[], None] | None = None

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count, button, settle_s, should_stop))
        return should_stop is None or not should_stop()

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        if self.cancel_on_glide is not None:
            self.cancel_on_glide()
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2, should_stop))
        return should_stop is None or not should_stop()

    def pointer_position(self) -> tuple[float, float]:
        return self.position


class RecordingOverlay:
    has_virtual_cursor = True

    def __init__(self) -> None:
        self.rings: list[tuple[list[float], str]] = []
        self.cleared = 0

    def ring(self, frame: list[float], label: str = "") -> None:
        self.rings.append((list(frame), label))

    def clear(self) -> None:
        self.cleared += 1


class HostWithoutInput:
    pass


@pytest.fixture(autouse=True)
def isolated_state():
    host.set_host(HostWithoutInput())
    command_target.clear()
    preferences.reset()
    try:
        yield
    finally:
        host.set_host(None)
        command_target.clear()
        preferences.reset()


def button(identifier: int = 1, label: str = "Board") -> Element:
    handle = "board" if identifier == 1 else f"target{identifier}"
    return Element(id=identifier, role="AXButton", kind="button", label=label, frame=list(FRAME), handle=handle)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def reader_for(*elements: Element) -> FakeReader:
    nodes: dict[str, dict[str, object]] = {}
    for element in elements:
        if element.handle is not None:
            nodes[element.handle] = {"AXRole": element.role, "AXTitle": element.label}
    return FakeReader(nodes)


def test_verified_ax_delivery_with_overlay_shows_the_cursor_without_gliding_or_blocking() -> None:
    target = button()
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(target), AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert overlay.rings == [(FRAME, "Board")]
    assert recording.glides == []
    assert executor.reader.ax.AS.performed == [("board", "AXPress")]


def test_each_new_target_retargets_the_virtual_cursor_without_moving_the_pointer() -> None:
    first = button()
    second = Element(id=2, role="AXButton", kind="button", label="Save", frame=list(SECOND_FRAME), handle="save")
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(first, second), AllowAll(), input_device=recording, overlay=overlay)

    executor.run(parse_line("press #1"), snapshot(first, second), "en")
    executor.run(parse_line("press #2"), snapshot(first, second), "en")

    assert overlay.rings == [(FRAME, "Board"), (SECOND_FRAME, "Save")]
    assert recording.glides == []
    assert executor.reader.ax.AS.performed == [("board", "AXPress"), ("save", "AXPress")]


def test_show_targets_off_keeps_the_virtual_cursor_and_pointer_still(tmp_path) -> None:
    preferences.save(preferences.Preferences(show_targets=False), str(tmp_path / "settings.json"))
    target = button()
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(target), AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert overlay.rings == [] and recording.glides == []


def test_a_stopped_action_emits_no_cursor_and_presses_nothing() -> None:
    target = button()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(target), AllowAll(), input_device=RecordingInput(), overlay=overlay)
    executor.stop.set()

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == STOPPED
    assert overlay.rings == [] and executor.reader.ax.AS.performed == []


def test_cancelling_the_cursor_keeps_independent_marks_on_the_overlay() -> None:
    target = button()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(target), AllowAll(), input_device=RecordingInput(), overlay=overlay)
    executor.run(parse_line("press #1"), snapshot(target), "en")

    executor.cancel_cursor()

    assert overlay.cleared == 0 and overlay.rings == [(FRAME, "Board")]


def test_native_double_click_with_overlay_keeps_the_physical_glide_and_rechecks() -> None:
    row = Element(id=1, role="AXRow", kind="row", label="file.txt",
                  frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(row), AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == DONE
    assert overlay.rings == [([100.0, 100.0, 300.0, 20.0], "file.txt")]
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(250.0, 110.0, 180)]
    assert recording.clicks == [(170.0, 110.0, 2, "left", 0.04, executor.stop.is_set)]


def test_native_drag_with_overlay_preserves_the_pointer_geometry_and_endpoints() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(source, target), AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == DONE
    assert overlay.rings == [([100.0, 100.0, 40.0, 20.0], "uno")]
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(120.0, 110.0, 180)]
    assert [(x1, y1, x2, y2) for x1, y1, x2, y2, _ in recording.drags] == [(120.0, 110.0, 330.0, 220.0)]


def test_interrupting_a_native_glide_with_overlay_stops_without_clicking() -> None:
    row = Element(id=1, role="AXRow", kind="row", label="file.txt",
                  frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(row), AllowAll(), input_device=recording, overlay=overlay)
    recording.cancel_on_glide = executor.stop.set

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == STOPPED
    assert overlay.rings == [([100.0, 100.0, 300.0, 20.0], "file.txt")]
    assert recording.clicks == []


def test_reduced_motion_skips_the_physical_glide_but_keeps_the_virtual_cursor(monkeypatch) -> None:
    from runtime.fast import config

    monkeypatch.setitem(config()["pointer"], "animate", False)
    row = Element(id=1, role="AXRow", kind="row", label="file.txt",
                  frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    recording = RecordingInput()
    overlay = RecordingOverlay()
    executor = Executor(reader_for(row), AllowAll(), input_device=recording, overlay=overlay)

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == DONE
    assert overlay.rings == [([100.0, 100.0, 300.0, 20.0], "file.txt")]
    assert recording.glides == []


def test_the_production_bridge_receives_the_foreground_cursor_ring() -> None:
    from runtime import wire
    from runtime.overlaybridge import OverlayBridge

    sent: list[object] = []
    target = button()
    executor = Executor(reader_for(target), AllowAll(), input_device=RecordingInput(),
                        overlay=OverlayBridge(sent.append))

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert sent == [wire.Overlay("ring", frame=(100.0, 100.0, 600.0, 400.0), label="Board", ms=1200.0)]


def test_the_service_cancels_the_executor_cursor_when_it_stops() -> None:
    from types import SimpleNamespace

    from runtime.service import Service

    cancelled: list[bool] = []
    service = Service(overlay=False)
    service.live = SimpleNamespace(ex=SimpleNamespace(cancel_cursor=lambda: cancelled.append(True)))

    service._emit("state", {"value": "stopped"})

    assert cancelled == [True]
