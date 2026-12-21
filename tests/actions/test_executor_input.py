from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import host, pointwords, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.host.base import DEFAULT_CLICK_SETTLE_SECONDS
from runtime.safety import AllowAll

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}
FRAME = [100.0, 100.0, 600.0, 400.0]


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
        self.AS = FakeAS()

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr_raw(self, handle: str, name: str) -> object:
        return self.attr(handle, name)

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]] | None = None) -> None:
        self.ax = FakeAX(nodes or {})

    def front(self) -> dict[str, object]:
        return dict(APP)


class RecordingInput:
    def __init__(self, position: tuple[float, float] = (0.0, 0.0)) -> None:
        self.clicks: list[tuple[float, float, int, str, float, object]] = []
        self.glides: list[tuple[float, float, int, object]] = []
        self.drags: list[tuple[float, float, float, float, object]] = []
        self.position = position
        self.position_reads = 0
        self.cancel_on_glide: Callable[[], None] | None = None
        self.cancel_on_drag: Callable[[], None] | None = None

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = DEFAULT_CLICK_SETTLE_SECONDS) -> None:
        self.clicks.append((x, y, count, button, settle_s, should_stop))

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        if self.cancel_on_glide is not None:
            self.cancel_on_glide()
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2, should_stop))
        if self.cancel_on_drag is not None:
            self.cancel_on_drag()
        return should_stop is None or not should_stop()

    def pointer_position(self) -> tuple[float, float]:
        self.position_reads += 1
        return self.position


class FakeScroller:
    def __init__(self) -> None:
        self.pages: list[str] = []

    def page(self, direction: str, should_stop: Callable[[], bool] | None = None) -> bool:
        self.pages.append(direction)
        return True


class WindowExecutor(Executor):
    def _window_frame(self, snap: Snapshot | None) -> list[float] | None:
        return [0.0, 0.0, 800.0, 600.0]


class HostWithoutInput:
    pass


class CountingHost:
    def __init__(self, input_device: RecordingInput) -> None:
        self._input = input_device
        self.input_reads = 0

    @property
    def input(self) -> RecordingInput:
        self.input_reads += 1
        return self._input


@pytest.fixture(autouse=True)
def isolated_state() -> Iterator[None]:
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
    return Element(id=identifier, role="AXButton", kind="button", label=label, frame=list(FRAME), handle="board")


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def reader_for(*elements: Element) -> FakeReader:
    nodes = {
        element.handle: {"AXRole": element.role, "AXTitle": element.label}
        for element in elements if element.handle is not None
    }
    return FakeReader(nodes)


def empty_point(_reader: object, _pid: int | None, _x: float, _y: float) -> pointwords.Under:
    return pointwords.Under(readable=True, inside=True, words="", name="")


def test_a_point_click_uses_the_injected_input_with_its_exact_coordinates() -> None:
    recording = RecordingInput()
    executor = Executor(reader_for(button()), AllowAll(), read_point=empty_point, input_device=recording)

    result = executor.run(parse_line("press #1 300 200"), snapshot(button()), "en")

    assert (result.status, result.fallback) == (DONE, "pixel")
    assert recording.clicks == [(400.0, 300.0, 1, "left", 0.0, executor.stop.is_set)]


def test_a_secondary_point_click_uses_the_right_button(monkeypatch) -> None:
    monkeypatch.setattr("runtime.keys.press", lambda combo, should_stop=None: True)
    recording = RecordingInput()
    executor = Executor(reader_for(button()), AllowAll(), read_point=empty_point, input_device=recording)

    result = executor.run(parse_line("menu #1 300 200"), snapshot(button()), "en")

    assert result.status == FAILED and "menu bar" in result.detail      # this fake shows no menu to read
    assert recording.clicks == [(400.0, 300.0, 1, "right", 0.0, executor.stop.is_set)]


def test_a_double_click_through_the_injected_input_uses_count_two() -> None:
    recording = RecordingInput()
    executor = Executor(reader_for(button()), AllowAll(), read_point=empty_point, input_device=recording)

    result = executor.run(parse_line("open #1 300 200"), snapshot(button()), "en")

    assert result.status == DONE
    assert recording.clicks == [(400.0, 300.0, 2, "left", 0.0, executor.stop.is_set)]


def test_opening_a_row_glides_then_double_clicks_with_the_default_settle_time() -> None:
    row = Element(id=1, role="AXRow", kind="row", label="file.txt",
                  frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    recording = RecordingInput()
    executor = Executor(reader_for(row), AllowAll(), input_device=recording)

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == DONE
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(250.0, 110.0, 180)]
    assert recording.clicks == [(170.0, 110.0, 2, "left", 0.04, executor.stop.is_set)]


def test_the_pointer_glides_through_the_injected_input_before_a_press() -> None:
    target = button()
    recording = RecordingInput()
    executor = Executor(reader_for(target), AllowAll(), input_device=recording)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(400.0, 300.0, 180)]
    should_stop = recording.glides[0][3]
    assert callable(should_stop) and should_stop() is False
    assert recording.clicks == [] and executor.reader.ax.AS.performed == [("board", "AXPress")]


def test_stopping_during_the_glide_stops_the_action_without_pressing() -> None:
    target = button()
    recording = RecordingInput()
    executor = Executor(reader_for(target), AllowAll(), input_device=recording)
    recording.cancel_on_glide = executor.stop.set

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == STOPPED
    assert recording.clicks == [] and executor.reader.ax.AS.performed == []
    assert recording.glides and recording.glides[0][3]() is True


def test_scroll_aims_the_pointer_through_the_injected_input() -> None:
    recording = RecordingInput(position=(10.0, 10.0))
    executor = WindowExecutor(FakeReader(), AllowAll(), input_device=recording)
    executor.scroller = FakeScroller()

    result = executor.run(parse_line("scroll down"), snapshot(), "en")

    assert result.status == DONE and executor.scroller.pages == ["down"]
    assert recording.position_reads == 1
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(400.0, 360.0, 120)]
    should_stop = recording.glides[0][3]
    assert callable(should_stop) and should_stop() is False


def test_a_drag_uses_the_injected_input_with_the_exact_endpoints() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    recording = RecordingInput()
    executor = Executor(reader_for(source, target), AllowAll(), input_device=recording)

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == DONE
    assert [(x, y, ms) for x, y, ms, _ in recording.glides] == [(120.0, 110.0, 180)]
    assert [(x1, y1, x2, y2) for x1, y1, x2, y2, _ in recording.drags] == [(120.0, 110.0, 330.0, 220.0)]
    should_stop = recording.drags[0][4]
    assert callable(should_stop) and should_stop() is False


def test_stopping_during_the_drag_stops_the_action() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    recording = RecordingInput()
    executor = Executor(reader_for(source, target), AllowAll(), input_device=recording)
    recording.cancel_on_drag = executor.stop.set

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert (result.status, result.detail) == (STOPPED, "stopped while dragging")
    assert recording.drags and recording.drags[0][4]() is True


def test_the_executor_resolves_the_host_input_lazily_only_when_used() -> None:
    recording = RecordingInput()
    lazy_host = CountingHost(recording)
    host.set_host(lazy_host)
    executor = Executor(reader_for(button()), AllowAll(), dry_run=True, read_point=empty_point)

    assert lazy_host.input_reads == 0
    executor.dry_run = False
    result = executor.run(parse_line("press #1 300 200"), snapshot(button()), "en")

    assert result.status == DONE and lazy_host.input_reads == 1
    assert recording.clicks == [(400.0, 300.0, 1, "left", 0.0, executor.stop.is_set)]


def test_an_injected_input_does_not_consult_the_host() -> None:
    recording = RecordingInput()
    executor = Executor(reader_for(button()), AllowAll(), dry_run=True,
                        read_point=empty_point, input_device=recording)
    executor.dry_run = False

    result = executor.run(parse_line("press #1 300 200"), snapshot(button()), "en")

    assert result.status == DONE
    assert recording.clicks == [(400.0, 300.0, 1, "left", 0.0, executor.stop.is_set)]


def test_an_unsupported_host_input_raises_instead_of_falling_back() -> None:
    executor = Executor(reader_for(button()), AllowAll(), dry_run=True)

    with pytest.raises(AttributeError):
        executor._pointer_input()
