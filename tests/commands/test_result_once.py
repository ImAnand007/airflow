from collections.abc import Iterator

import pytest

from runtime.axtree import Element, Snapshot
from runtime.context import front_url
from runtime.executor import DONE, REFUSED
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, make

CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61,
          "path": "/Applications/Google Chrome.app"}
RESULT_URL = "https://duckduckgo.com/?q=freefall"
PRESSED = "press #1"


class FakePageAccessibility:
    def __init__(self) -> None:
        self.nodes = {
            "app61": {"AXFocusedWindow": "window"},
            "window": {"AXDocument": RESULT_URL},
        }

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: str, name: str) -> str | None:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: str, name: str) -> str | None:
        return self.nodes.get(handle, {}).get(name)


class BrowserReader:
    def __init__(self) -> None:
        self.ax = FakePageAccessibility()
        self.pumps: list[float] = []

    def front(self) -> dict:
        return dict(CHROME)

    def pump(self, seconds: float) -> None:
        self.pumps.append(seconds)


class FakeInput:
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop=None) -> None:
        self.clicks.append((x, y))


class FakeHost:
    def __init__(self) -> None:
        self.input = FakeInput()


@pytest.fixture(autouse=True)
def fake_host() -> Iterator[FakeInput]:
    from runtime import host
    installed = FakeHost()
    host.set_host(installed)
    yield installed.input
    host.set_host(None)


def _command(status: str = DONE, dry_run: bool = False) -> tuple[LiveCommand, FakeExecutor, BrowserReader]:
    lc, ex, session = make({}, statuses={PRESSED: status}, dry_run=dry_run)
    reader = BrowserReader()
    session.reader = reader
    return lc, ex, reader


def _link() -> Element:
    return Element(id=1, role="AXLink", kind="link", label="The result", frame=[10.0, 10.0, 100.0, 20.0],
                   in_web=True, href="https://example.org")


def _snapshot(link: Element) -> Snapshot:
    return Snapshot(app=dict(CHROME), elements=[link])


def test_a_successful_result_is_pressed_once_even_when_the_address_stays_the_same(
        fake_host: FakeInput) -> None:
    lc, ex, reader = _command(DONE)
    link = _link()
    before = front_url(reader)

    result = lc._press_result(link, _snapshot(link), "en")

    assert before == RESULT_URL
    assert ex.ran == [PRESSED] and result.status == DONE
    assert front_url(reader) == before
    assert reader.pumps == [] and fake_host.clicks == []
    lc.close()


def test_a_refused_result_is_pressed_once_without_a_follow_up_click(fake_host: FakeInput) -> None:
    lc, ex, _ = _command(REFUSED)
    link = _link()

    result = lc._press_result(link, _snapshot(link), "en")

    assert ex.ran == [PRESSED] and result.status == REFUSED
    assert fake_host.clicks == []
    lc.close()


def test_a_stopped_result_is_pressed_once_without_a_follow_up_click(fake_host: FakeInput) -> None:
    lc, ex, _ = _command(DONE)
    ex.stop.set()
    link = _link()

    result = lc._press_result(link, _snapshot(link), "en")

    assert ex.ran == [PRESSED] and result.status == DONE
    assert fake_host.clicks == []
    lc.close()


def test_a_dry_run_result_is_pressed_once_without_a_follow_up_click(fake_host: FakeInput) -> None:
    lc, ex, _ = _command(DONE, dry_run=True)
    link = _link()

    lc._press_result(link, _snapshot(link), "en")

    assert ex.ran == [PRESSED]
    assert fake_host.clicks == []
    lc.close()
