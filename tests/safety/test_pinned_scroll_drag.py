from collections.abc import Callable, Iterator

import pytest

from runtime import keys, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import FAILED, Executor
from runtime.safety import AllowAll

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
DETAIL = "this needs the window in front"


class FakeAS:
    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        return 0


class FakeAX:
    def __init__(self) -> None:
        self.nodes: dict[object, dict[str, object]] = {}
        self.AS = FakeAS()
        self.sets: list[tuple[object, str, object]] = []
        self.front_pid = MUSIC["pid"]
        self.after_target_front: Callable[[], None] | None = None

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        if self.after_target_front is not None and self.front_pid == NOTES["pid"]:
            after, self.after_target_front = self.after_target_front, None
            after()
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        if name == "AXFrontmost":
            self.front_pid = int(str(handle).removeprefix("app"))
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self) -> None:
        self.by_pid = {NOTES["pid"]: NOTES, MUSIC["pid"]: MUSIC}
        self.ax = FakeAX()
        self.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
        self.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}

    def actual_front(self) -> dict[str, object]:
        return self.by_pid.get(self.ax.front_pid, MUSIC)

    def front(self) -> dict[str, object]:
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self) -> list[dict[str, object]]:
        return list(self.by_pid.values())

    def pump(self, seconds: float) -> None:
        return None


class Hands:
    def __init__(self, position: tuple[float, float] = (10.0, 10.0)) -> None:
        self.position = position
        self.glides: list[tuple[float, float]] = []
        self.drags: list[tuple[float, float, float, float]] = []
        self.after_position: Callable[[], None] | None = None
        self.after_glide: Callable[[], None] | None = None

    def pointer_position(self) -> tuple[float, float]:
        if self.after_position is not None:
            self.after_position()
        return self.position

    def pointer_idle_seconds(self) -> float:
        return 60.0

    def move_pointer(self, x: float, y: float) -> None:
        self.position = (x, y)

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y))
        self.position = (x, y)
        if self.after_glide is not None:
            self.after_glide()
        return should_stop is None or not should_stop()

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2))
        return should_stop is None or not should_stop()


class FakeScroller:
    def __init__(self) -> None:
        self.pages: list[str] = []

    def page(self, direction: str, fraction: float = 0.8,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.pages.append(direction)
        return True

    def edge(self, direction: str, should_stop: Callable[[], bool] | None = None) -> bool:
        self.pages.append(direction)
        return True


class FramedExecutor(Executor):
    def _window_frame(self, snap: object) -> list[float]:
        return [0.0, 0.0, 800.0, 600.0]


@pytest.fixture
def background(tmp_path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), path=str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        command_target.clear()
        preferences.reset()
        keys.acting_on(None)


def pinned_reader() -> FakeReader:
    reader = FakeReader()
    reader.ax.front_pid = NOTES["pid"]
    assert command_target.pin(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    return reader


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(NOTES), elements=list(elements))


def switch_front_if(reader: FakeReader, expected: dict[str, object], new: dict[str, object]) -> None:
    if reader.ax.front_pid == expected["pid"]:
        reader.ax.front_pid = int(new["pid"])


def front_requests(reader: FakeReader) -> list[tuple[object, str, object]]:
    return [change for change in reader.ax.sets if change[:2] == (f"app{NOTES['pid']}", "AXFrontmost")]


def test_a_scroll_does_not_turn_the_wheel_when_another_app_switches_after_aiming(background) -> None:
    reader = pinned_reader()
    hands = Hands()
    hands.after_glide = lambda: switch_front_if(reader, NOTES, MUSIC)
    scroller = FakeScroller()
    executor = FramedExecutor(reader, AllowAll(), input_device=hands)
    executor._background_pointer = hands
    executor.scroller = scroller

    result = executor.run(parse_line("scroll down"), snapshot(), "en")

    assert result.status == FAILED and result.detail == DETAIL
    assert hands.glides == [(400.0, 360.0)] and scroller.pages == []
    assert len(front_requests(reader)) == 1


def test_a_scroll_does_not_glide_when_another_app_switches_during_aiming(background) -> None:
    reader = pinned_reader()
    hands = Hands()
    hands.after_position = lambda: switch_front_if(reader, NOTES, MUSIC)
    scroller = FakeScroller()
    executor = FramedExecutor(reader, AllowAll(), input_device=hands)
    executor._background_pointer = hands
    executor.scroller = scroller

    result = executor.run(parse_line("scroll down"), snapshot(), "en")

    assert result.status == FAILED and result.detail == DETAIL
    assert hands.glides == [] and scroller.pages == []
    assert len(front_requests(reader)) == 1


def test_a_drag_does_not_start_when_another_app_switches_after_the_pointer_check(background) -> None:
    reader = pinned_reader()
    reader.ax.nodes.update({"a": {"AXRole": "AXButton", "AXTitle": "uno"},
                            "b": {"AXRole": "AXButton", "AXTitle": "dos"}})
    reader.ax.after_target_front = lambda: switch_front_if(reader, NOTES, MUSIC)
    hands = Hands()
    first = Element(id=1, role="AXButton", kind="button", label="uno", frame=[100.0, 100.0, 40.0, 20.0], handle="a")
    second = Element(id=2, role="AXButton", kind="button", label="dos", frame=[300.0, 200.0, 60.0, 40.0], handle="b")
    executor = FramedExecutor(reader, AllowAll(), input_device=hands)
    executor._background_pointer = hands

    result = executor.run(parse_line("drag #1 #2"), snapshot(first, second), "en")

    assert result.status == FAILED and result.detail == DETAIL
    assert hands.drags == []
    assert len(front_requests(reader)) == 1
