from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, Executor, Result
from runtime.result import plain_open_detail
from runtime.safety import AllowAll


BROWSER = {"name": "Browser", "bundle_id": "test.browser", "pid": 61, "path": "/Applications/Browser.app"}
FRONT_ADDRESS = "https://example.com"


class Reader:
    def pump(self, seconds: float) -> None:
        return None


class Browser(Executor):
    def __init__(self, front_address: str = FRONT_ADDRESS) -> None:
        super().__init__(Reader(), AllowAll(), dry_run=True)
        self.dry_run = False
        self.browser = BROWSER["path"]
        self.navigations: list[tuple[str, bool]] = []
        self.front_address = front_address

    def _navigate(self, browser_path: str, url: str, in_new_tab: bool = False) -> str | None:
        self.navigations.append((url, in_new_tab))

        return self.front_address if in_new_tab else "same tab"


def _open(line: str, front_address: str = FRONT_ADDRESS) -> tuple[Result, Browser]:
    browser = Browser(front_address)

    return browser.run(parse_line(line), Snapshot(app=dict(BROWSER)), "en"), browser


def test_the_new_tab_form_asks_the_browser_for_a_new_tab_and_reports_it_in_front() -> None:
    result, browser = _open('open_url "https://example.com" tab')

    assert result.status == DONE and result.detail == "new tab, in front" and result.new_tab is True
    assert browser.navigations == [("https://example.com", True)]


def test_the_new_tab_form_fails_when_the_front_tab_is_on_another_site() -> None:
    result, _ = _open('open_url "https://example.com" tab', front_address="https://elsewhere.test/other")

    assert result.status == FAILED and result.new_tab is False
    assert result.detail == "the front tab shows https://elsewhere.test/other"


def test_the_new_tab_form_reads_a_redirect_to_the_same_site_as_the_requested_page() -> None:
    result, _ = _open('open_url "https://example.com/story" tab',
                      front_address="https://www.example.com/story/")

    assert result.status == DONE and result.detail == "new tab, in front"


def test_the_plain_form_loads_in_the_tab_in_front() -> None:
    result, browser = _open('open_url "https://example.com"')

    assert result.status == DONE and result.detail == "same tab" and result.new_tab is False
    assert browser.navigations == [("https://example.com", False)]


def test_a_generic_open_never_claims_a_new_tab_it_did_not_read_back() -> None:
    assert plain_open_detail(True, "") == ("opened", "opened")
    assert plain_open_detail(True, "some failure") == ("some failure", "opened")
    assert plain_open_detail(False, "") == ("new tab", "new tab")
