from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, Executor, Result
from runtime.result import plain_open_detail
from runtime.safety import AllowAll


BROWSER = {"name": "Browser", "bundle_id": "test.browser", "pid": 61, "path": "/Applications/Browser.app"}


class Reader:
    def pump(self, seconds: float) -> None:
        return None


class Browser(Executor):
    def __init__(self) -> None:
        super().__init__(Reader(), AllowAll(), dry_run=True)
        self.dry_run = False
        self.browser = BROWSER["path"]
        self.navigations: list[tuple[str, bool]] = []

    def _navigate(self, browser_path: str, url: str, in_new_tab: bool = False) -> str | None:
        self.navigations.append((url, in_new_tab))

        return "new tab" if in_new_tab else "same tab"


def _open(line: str) -> tuple[Result, Browser]:
    browser = Browser()

    return browser.run(parse_line(line), Snapshot(app=dict(BROWSER)), "en"), browser


def test_the_new_tab_form_asks_the_browser_for_a_new_tab() -> None:
    result, browser = _open('open_url "https://example.com" tab')

    assert result.status == DONE and result.detail == "new tab" and result.new_tab is True
    assert browser.navigations == [("https://example.com", True)]


def test_the_plain_form_loads_in_the_tab_in_front() -> None:
    result, browser = _open('open_url "https://example.com"')

    assert result.status == DONE and result.detail == "same tab" and result.new_tab is False
    assert browser.navigations == [("https://example.com", False)]


def test_a_generic_open_never_claims_a_new_tab_it_did_not_read_back() -> None:
    assert plain_open_detail(True, "") == ("opened", "opened")
    assert plain_open_detail(True, "some failure") == ("some failure", "opened")
    assert plain_open_detail(False, "") == ("new tab", "new tab")
