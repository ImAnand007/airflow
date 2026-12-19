from collections.abc import Iterator

import pytest

from runtime import target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, STOPPED, Executor, Result
from runtime.safety import AllowAll

BROWSER = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61, "path": "/Browser.app"}
MUSIC = {"name": "Music", "pid": 51}


class RestingPointer:
    def pointer_position(self) -> tuple[float, float]:
        return 300.0, 200.0

    def pointer_idle_seconds(self) -> float:
        return 60.0

    def move_pointer(self, x: float, y: float) -> None:
        raise AssertionError("The pointer never moved")


class Accessibility:
    def __init__(self) -> None:
        self.front = BROWSER
        self.windows = {"window": {"AXRole": "AXWindow", "AXWindowNumber": 77}, 61: {"AXFocusedWindow": "window"}}

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        return self.windows.get(handle, {}).get(name)

    attr = attr_raw

    def set_attr(self, handle: object, name: str, setting: bool) -> int:
        assert (handle, name, setting) == (51, "AXFrontmost", True)
        self.front = MUSIC
        return 0


class Reader:
    def __init__(self) -> None:
        self.ax = Accessibility()
        self.activate_after = 0

    def actual_front(self) -> dict[str, object]:
        return self.ax.front

    def pump(self, seconds: float) -> None:
        self.activate_after -= 1
        if self.activate_after == 0:
            self.ax.front = BROWSER


class Browser(Executor):
    _background_pointer = RestingPointer()

    def __init__(self, reader: Reader) -> None:
        super().__init__(reader, AllowAll(), dry_run=True)
        self.dry_run = False
        self.browser = BROWSER["path"]
        self.close_on_load = False
        self.activate_on_load = False
        self.stop_on_load = False
        self.navigations = 0

    def _opens_in_background(self) -> bool:
        return True

    def _navigate_in_window(self, pinned: target.Target, url: str) -> str:
        assert pinned.window_number == 77
        self.navigations += 1
        return "same tab"

    def _wait_for_background_load(self, pinned: target.Target) -> None:
        if self.stop_on_load:
            self.stop.set()
        if self.activate_on_load:
            self.reader.ax.front = BROWSER
        if self.close_on_load:
            self.reader.ax.windows.pop("window")
            self.reader.ax.windows[61]["AXFocusedWindow"] = "another"

    def open_page(self) -> Result:
        return self.run(parse_line('open_url "https://example.com"'), Snapshot(app=dict(BROWSER)), "en")


@pytest.fixture
def browser() -> Iterator[Browser]:
    reader = Reader()
    assert target.pin_window(reader) is not None
    reader.ax.front = MUSIC
    try:
        yield Browser(reader)
    finally:
        target.clear()


def test_a_browser_that_stays_behind_leaves_the_front_alone(browser: Browser) -> None:
    result = browser.open_page()

    assert result.status == DONE and result.detail == "same tab"
    assert browser.reader.ax.front == MUSIC


def test_the_users_app_is_restored_after_delayed_activation(browser: Browser) -> None:
    browser.reader.activate_after = 3

    result = browser.open_page()

    assert result.status == DONE and "brought to the front" in result.detail
    assert browser.reader.ax.front == MUSIC


def test_chrome_gives_back_focus_after_loading(browser: Browser) -> None:
    browser.activate_on_load = True

    result = browser.open_page()

    assert result.status == DONE and browser.reader.ax.front == MUSIC
    assert browser.navigations == 1


def test_takeover_leaves_focus_with_the_user(browser: Browser) -> None:
    browser.activate_on_load = browser.stop_on_load = True

    assert browser.open_page().status == STOPPED
    assert browser.reader.ax.front == BROWSER


@pytest.mark.parametrize("activated", [True, False])
def test_closing_the_window_stops_navigation_and_restores_focus(browser: Browser, activated: bool) -> None:
    browser.activate_on_load = activated
    browser.close_on_load = True

    result = browser.open_page()

    assert result.status == FAILED and result.detail == target.WINDOW_CLOSED
    assert target.window_closed() and target.current() is None
    assert browser.reader.ax.front == MUSIC and browser.navigations == 1
