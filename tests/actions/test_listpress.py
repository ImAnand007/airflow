from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll
from runtime.snapshot import Element, Snapshot

from .background_fakes import FakeEvents

FILES = {"name": "Files", "bundle_id": "org.example.files", "pid": 11, "path": "/Applications/Files.app"}
NOTES = {"name": "Notes", "bundle_id": "org.example.notes", "pid": 12, "path": "/Applications/Notes.app"}
FRAME = [100.0, 100.0, 60.0, 60.0]


class Services:
    """An app that opens a file as soon as its item is pressed through accessibility."""

    def __init__(self) -> None:
        self.performed: list[tuple[object, str]] = []
        self.hit: object = None

    def AXUIElementCopyElementAtPosition(self, app: object, x: float, y: float, output: None) -> tuple[int, object]:
        return 0, self.hit

    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, list[str]]:
        return 0, ["AXPress"]

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        self.performed.append((handle, action))
        return 0


class Accessibility:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes, self.AS = nodes, Services()

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(str(handle), {}).get(name)

    attr = attr_raw

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        return {name: self.attr_raw(handle, name) for name in names}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        if name not in self.nodes[str(handle)]:
            return -25205
        self.nodes[str(handle)][name] = value
        for item in value if isinstance(value, list) else ():
            self.nodes[item]["AXSelected"] = True
        return 0


class Reader:
    def __init__(self, nodes: dict[str, dict[str, object]], in_front: dict[str, object]) -> None:
        self.ax, self.in_front = Accessibility(nodes), in_front

    def actual_front(self) -> dict[str, object]:
        return self.in_front

    def front(self) -> dict[str, object]:
        return command_target.pinned_front(self) or self.in_front

    def running_apps(self) -> list[dict[str, object]]:
        return [FILES, self.in_front]

    def pump(self, seconds: float) -> None:
        return None


class Hands:
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float, int]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count))
        return True

    def glide_to(self, x: float, y: float, ms: int = 180, should_stop: Callable[[], bool] | None = None) -> bool:
        return True

    def pointer_position(self) -> tuple[float, float]:
        return 0.0, 0.0


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    preferences.reset()
    command_target.clear()
    yield
    preferences.reset()
    command_target.clear()


def _item(role: str, kind: str, holder: dict[str, object]) -> tuple[Snapshot, dict[str, dict[str, object]]]:
    nodes = {"list": holder, "item": {"AXRole": role, "AXTitle": "letter.txt", "AXFrame": FRAME, "AXEnabled": True,
                                      "AXSelected": False, "AXParent": "list"}}
    return Snapshot(dict(FILES), elements=[Element(1, role, kind, "letter.txt", frame=FRAME, handle="item")]), nodes


def test_opening_a_picture_of_a_list_double_clicks_it() -> None:
    snapshot, nodes = _item("AXImage", "icon", {"AXRole": "AXList", "AXSelectedChildren": []})
    hands = Hands()

    result = Executor(Reader(nodes, FILES), AllowAll(), input_device=hands).run(parse_line("open #1"), snapshot, "en")

    assert (result.status, result.detail) == (DONE, "opened")
    assert hands.clicks == [(130.0, 130.0, 2)]


def test_opening_a_picture_that_is_in_no_list_presses_it() -> None:
    snapshot, nodes = _item("AXImage", "icon", {"AXRole": "AXGroup"})
    hands, reader = Hands(), Reader(nodes, FILES)

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("open #1"), snapshot, "en")

    assert result.status == DONE and not hands.clicks
    assert reader.ax.AS.performed == [("item", "AXPress")]


@pytest.mark.parametrize(("role", "kind", "holder", "chosen"), [
    ("AXRow", "row", {"AXRole": "AXOutline", "AXSelectedRows": []}, "AXSelectedRows"),
    ("AXImage", "icon", {"AXRole": "AXList", "AXSelectedChildren": []}, "AXSelectedChildren")])
def test_a_press_on_an_item_of_a_list_behind_another_app_selects_it_and_does_not_open_it(
        role: str, kind: str, holder: dict[str, object], chosen: str) -> None:
    snapshot, nodes = _item(role, kind, holder)
    reader = Reader(nodes, FILES)
    executor = Executor(reader, AllowAll(), input_device=Hands())
    executor.pid_events = FakeEvents()
    assert command_target.pin(reader) is not None
    reader.in_front = NOTES

    result = executor.run(parse_line("press #1"), snapshot, "en")

    assert (result.status, result.detail) == (DONE, "selected")
    assert nodes["list"][chosen] == ["item"] and reader.ax.AS.performed == []


def _column_item(name: str) -> tuple[Snapshot, dict[str, dict[str, object]]]:
    nodes = {"list": {"AXRole": "AXList", "AXSelectedChildren": []},
             "item": {"AXRole": "AXTextField", "AXValue": name, "AXFrame": FRAME, "AXEnabled": True,
                      "AXParent": "list"}}
    item = Element(1, "AXTextField", "icon", name[:80], frame=FRAME, handle="item", child_derived=True, value=name)

    return Snapshot(dict(FILES), elements=[item]), nodes


@pytest.mark.parametrize("name", ["letter.txt", "the quarterly report of the northern region, second draft, final.txt"])
def test_an_item_of_a_column_is_selected_by_a_press_and_double_clicked_to_open_it(name: str) -> None:
    snapshot, nodes = _column_item(name)
    hands, reader = Hands(), Reader(nodes, FILES)
    reader.ax.AS.hit = "item"
    executor = Executor(reader, AllowAll(), input_device=hands)

    pressed = executor.run(parse_line("press #1"), snapshot, "en")
    opened = executor.run(parse_line("open #1"), snapshot, "en")

    assert (pressed.status, pressed.detail) == (DONE, "selected") and nodes["list"]["AXSelectedChildren"] == ["item"]
    assert (opened.status, opened.detail) == (DONE, "opened") and hands.clicks == [(130.0, 130.0, 2)]
    assert reader.ax.AS.performed == []


def test_opening_an_item_of_a_collection_double_clicks_the_text_that_names_it() -> None:
    snapshot, nodes = _item("AXGroup", "icon", {"AXRole": "AXList", "AXSelectedChildren": []})
    nodes["name"] = {"AXRole": "AXStaticText", "AXValue": "letter.txt", "AXParent": "item"}
    hands, reader = Hands(), Reader(nodes, FILES)
    reader.ax.AS.hit = "name"

    result = Executor(reader, AllowAll(), input_device=hands).run(parse_line("open #1"), snapshot, "en")

    assert (result.status, result.detail) == (DONE, "opened")
    assert hands.clicks == [(130.0, 130.0, 2)]
