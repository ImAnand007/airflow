from collections.abc import Iterator

import pytest

from runtime import capabilities, handback
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, Executor, Result
from runtime.safety import AllowAll

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61,
          "path": "/Applications/Google Chrome.app"}
FIREFOX = {"name": "Firefox", "bundle_id": "org.mozilla.firefox", "pid": 21, "path": "/Applications/Firefox.app"}


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


class FakeAS:
    def __init__(self) -> None:
        self.actions: dict[object, list[str]] = {}

    def AXUIElementCopyActionNames(self, handle: object, _: None) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle: object, name: str, output: None) -> tuple[int, None]:
        return -25205, None

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        return 0


class FakeAX:
    def __init__(self) -> None:
        self.nodes: dict[object, dict[str, object]] = {}
        self.sets: list[tuple[object, str, object]] = []
        self.AS = FakeAS()
        self.front_pid = 0

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: tuple[str, ...]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{int(pid)}"


class FakeReader:
    def __init__(self, records: list[dict], front_pid: int) -> None:
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in records}
        self.ax.front_pid = front_pid
        self.pumps = 0

    def actual_front(self) -> dict | None:
        return self.records.get(self.ax.front_pid)

    def front(self) -> dict | None:
        return command_target.pinned_front(self) or self.actual_front()

    def pump(self, seconds: float) -> None:
        self.pumps += 1


class Background(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, AllowAll(), dry_run=True)
        self.dry_run = False

    def _opens_in_background(self) -> bool:
        return command_target.current() is not None


class Quiet(Background):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader)
        self.sent: list[tuple[str, str]] = []

    def _type_text(self, text: str) -> bool:
        self.sent.append(("type", text))
        return True

    def _press(self, combo: str) -> bool:
        self.sent.append(("press", combo))
        return True

    @staticmethod
    def _secure() -> bool:
        return False


class NotScripted(Background):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader)
        self.scripted = False
        self.opened: list[tuple[str, str]] = []

    def _open_in_background(self, action, browser: str, url: str) -> Result:
        self.scripted = True
        raise AssertionError("a browser without scripting was scripted")

    def _open_page_without_the_front(self, action, browser: str, url: str) -> Result:
        self.opened.append((browser, url))
        return Result(DONE, action.line())


class Loading(Background):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader)
        self.loading_calls = 0

    def _scripting_kind(self, browser_path: str) -> str | None:
        return "chromium"

    def _chromium_loading(self, pinned: command_target.Target) -> bool:
        self.loading_calls += 1
        return True


class RestingPointer:
    def pointer_position(self) -> tuple[float, float]:
        return 300.0, 200.0

    def pointer_idle_seconds(self) -> float:
        return 60.0

    def move_pointer(self, x: float, y: float) -> None:
        raise AssertionError("the pointer never moved")


class Closing(Background):
    _background_pointer = RestingPointer()

    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader)
        self.navigations = 0

    def _scripting_kind(self, browser_path: str) -> str | None:
        return "chromium"

    def _navigate_in_window(self, pinned: command_target.Target, url: str) -> str | None:
        self.navigations += 1
        return "same tab"

    def _wait_for_background_load(self, pinned: command_target.Target) -> None:
        self.reader.ax.nodes.pop("win", None)
        self.reader.ax.nodes[f"app{CHROME['pid']}"]["AXFocusedWindow"] = "other"


def pin(reader: FakeReader, record: dict) -> None:
    reader.ax.nodes[f"app{record['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None


def a_name_field(reader: FakeReader, actions: tuple[str, ...] = ("AXConfirm", "AXCancel")) -> None:
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = "field"
    reader.ax.nodes["field"] = {"AXRole": "AXTextField", "AXValue": "sin título",
                                "AXWindow": "win", "AXParent": "cell"}
    reader.ax.nodes["cell"] = {"AXRole": "AXCell"}
    reader.ax.AS.actions["field"] = list(actions)


def test_finder_is_observed_to_edit_a_name_field_in_its_window() -> None:
    operation = capabilities.BackgroundOperation.EDIT_NAME_FIELD

    assert capabilities.can_work_in_background("com.apple.finder", operation) is True


def test_a_scriptable_browser_is_observed_to_load_a_page_in_its_window() -> None:
    operation = capabilities.BackgroundOperation.NAVIGATE_WINDOW

    assert capabilities.can_work_in_background("com.google.Chrome", operation) is True


def test_a_browser_without_scripting_is_unknown() -> None:
    operation = capabilities.BackgroundOperation.NAVIGATE_WINDOW

    assert capabilities.support("org.mozilla.firefox", operation) is capabilities.Support.UNKNOWN
    assert capabilities.can_work_in_background("org.mozilla.firefox", operation) is False


def test_an_app_never_seen_is_unknown_for_every_operation() -> None:
    for operation in capabilities.BackgroundOperation:
        assert capabilities.support("com.apple.Notes", operation) is capabilities.Support.UNKNOWN


def test_target_in_front_reports_the_app_that_holds_the_front() -> None:
    reader = FakeReader([CHROME, MUSIC], MUSIC["pid"])

    assert handback.target_in_front(reader, MUSIC["pid"]) is True
    assert handback.target_in_front(reader, CHROME["pid"]) is False
    assert handback.target_in_front(reader, 0) is False


def test_a_scriptable_browser_target_is_scripted_in_the_background() -> None:
    reader = FakeReader([CHROME, MUSIC], CHROME["pid"])
    pin(reader, CHROME)
    reader.ax.front_pid = MUSIC["pid"]

    assert Background(reader)._window_navigation_supported() is True


def test_a_browser_target_without_scripting_is_not_scripted_in_the_background() -> None:
    reader = FakeReader([FIREFOX, MUSIC], FIREFOX["pid"])
    pin(reader, FIREFOX)
    reader.ax.front_pid = MUSIC["pid"]

    assert Background(reader)._window_navigation_supported() is False


def test_a_background_browser_without_scripting_opens_a_new_tab_instead() -> None:
    reader = FakeReader([FIREFOX, MUSIC], FIREFOX["pid"])
    pin(reader, FIREFOX)
    reader.ax.front_pid = MUSIC["pid"]
    ex = NotScripted(reader)
    ex.browser = FIREFOX["path"]

    result = ex.run(parse_line('open_url "https://example.com"'), Snapshot(app=dict(FIREFOX)), "en")

    assert result.status == DONE and ex.scripted is False
    assert ex.opened == [(FIREFOX["path"], "https://example.com")]


def test_only_an_observed_app_is_edited_in_its_window() -> None:
    reader = FakeReader([FINDER, MUSIC], FINDER["pid"])
    pin(reader, FINDER)
    reader.ax.front_pid = MUSIC["pid"]

    assert Background(reader)._background_finder() is not None

    other = FakeReader([NOTES, MUSIC], NOTES["pid"])
    pin(other, NOTES)
    other.ax.front_pid = MUSIC["pid"]

    assert Background(other)._background_finder() is None


def test_a_name_field_without_a_commit_action_is_refused_and_never_typed() -> None:
    reader = FakeReader([FINDER, MUSIC], FINDER["pid"])
    pin(reader, FINDER)
    a_name_field(reader, actions=())
    reader.ax.front_pid = MUSIC["pid"]
    ex = Quiet(reader)

    result = ex.run(parse_line('type "nueva carpeta"'), Snapshot(app=dict(FINDER)), "en")

    assert result.status == FAILED and result.detail == "the field cannot be named in its window"
    assert not reader.ax.sets and ex.sent == []


def test_the_load_wait_stops_as_soon_as_the_browser_takes_the_front() -> None:
    reader = FakeReader([CHROME, MUSIC], CHROME["pid"])
    pin(reader, CHROME)
    reader.ax.front_pid = MUSIC["pid"]
    ex = Loading(reader)
    pinned = command_target.current()

    def comes_forward(seconds: float) -> None:
        reader.pumps += 1
        reader.ax.front_pid = CHROME["pid"]

    reader.pump = comes_forward

    ex._wait_for_background_load(pinned)

    assert reader.pumps == 1 and ex.loading_calls == 0


def test_a_browser_window_closed_while_loading_stops_the_command() -> None:
    reader = FakeReader([CHROME, MUSIC], CHROME["pid"])
    pin(reader, CHROME)
    reader.ax.front_pid = MUSIC["pid"]
    ex = Closing(reader)
    ex.browser = CHROME["path"]

    result = ex.run(parse_line('open_url "https://example.com"'), Snapshot(app=dict(CHROME)), "en")

    assert result.status == FAILED and result.detail == command_target.WINDOW_CLOSED
    assert ex.navigations == 1 and reader.ax.front_pid == MUSIC["pid"]
