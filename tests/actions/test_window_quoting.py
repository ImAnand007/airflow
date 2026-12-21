from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from runtime.host.window_script import (
    CURRENT_TAB_TIMEOUT_IN_SECONDS,
    LOADING_TIMEOUT_IN_SECONDS,
    WINDOW_SCRIPT_TIMEOUT_IN_SECONDS,
    is_chromium_loading,
    navigate_current_tab,
    navigate_new_tab,
    run_window_script,
    window_script,
)

FRAME = [0.0, 33.0, 1512.0, 862.0]
URL = "https://example.com/"
CHROME = "/Applications/Google Chrome.app"


class FakeRunner:
    def __init__(self, stdout: str = "", returncode: int = 0,
                 error: Exception | None = None, missing: bool = False) -> None:
        self.stdout = stdout
        self.returncode = returncode
        self.error = error
        self.missing = missing
        self.calls: list[tuple[str, int]] = []

    def __call__(self, script: str, timeout_in_seconds: int) -> SimpleNamespace | None:
        self.calls.append((script, timeout_in_seconds))
        if self.error is not None:
            raise self.error
        if self.missing:
            return None

        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout)


def test_navigate_current_tab_keeps_the_chromium_script_unchanged() -> None:
    runner = FakeRunner()

    assert navigate_current_tab(CHROME, URL, "chromium", run=runner) == "same tab"

    assert runner.calls == [(
        'tell application "Google Chrome"\n if (count of windows) = 0 then\n make new window\n end if\n'
        f' set URL of active tab of front window to "{URL}"\n activate\nend tell',
        CURRENT_TAB_TIMEOUT_IN_SECONDS,
    )]


def test_navigate_current_tab_keeps_the_safari_script_unchanged() -> None:
    runner = FakeRunner()

    assert navigate_current_tab("/Applications/Safari.app", URL, "safari", run=runner) == "same tab"

    assert runner.calls == [(
        'tell application "Safari"\n if (count of windows) = 0 then\n'
        f' make new document with properties {{URL:"{URL}"}}\n'
        f' else\n set URL of front document to "{URL}"\n end if\n activate\nend tell',
        CURRENT_TAB_TIMEOUT_IN_SECONDS,
    )]


@pytest.mark.parametrize("browser_path, literal", [
    ('/Applications/Browser "Pro".app', '"Browser \\"Pro\\""'),
    ("/Applications/Browser \\.app", '"Browser \\\\"'),
])
def test_navigate_current_tab_escapes_application_names_in_scripts(
        browser_path: str, literal: str) -> None:
    runner = FakeRunner()

    assert navigate_current_tab(browser_path, URL, "chromium", run=runner) == "same tab"
    assert runner.calls[0][0].startswith(f"tell application {literal}\n")


def test_navigate_new_tab_activates_the_chromium_tab_and_reads_its_address_back() -> None:
    runner = FakeRunner(stdout=f"{URL}\n")

    assert navigate_new_tab(CHROME, URL, "chromium", run=runner) == URL

    assert runner.calls == [(
        'tell application "Google Chrome"\n if (count of windows) = 0 then\n make new window\n end if\n'
        ' set front_window to front window\n set before_count to count of tabs of front_window\n'
        f' tell front_window to make new tab with properties {{URL:"{URL}"}}\n'
        ' set active tab index of front_window to (count of tabs of front_window)\n'
        ' if (count of tabs of front_window) <= before_count then return ""\n'
        ' activate\n repeat 30 times\n  set front_address to URL of active tab of front_window\n'
        '  if front_address is not "" then return front_address\n  delay 0.1\n end repeat\n return ""\nend tell',
        CURRENT_TAB_TIMEOUT_IN_SECONDS,
    )]


def test_navigate_new_tab_activates_the_safari_tab_and_reads_its_address_back() -> None:
    runner = FakeRunner(stdout=f"{URL}\n")

    assert navigate_new_tab("/Applications/Safari.app", URL, "safari", run=runner) == URL

    assert runner.calls == [(
        'tell application "Safari"\n if (count of windows) = 0 then\n'
        f'  make new document with properties {{URL:"{URL}"}}\n'
        ' else\n  set before_count to count of tabs of front window\n'
        f'  tell front window to set current tab to (make new tab with properties {{URL:"{URL}"}})\n'
        '  if (count of tabs of front window) <= before_count then return ""\n'
        ' end if\n set front_window to front window\n'
        ' activate\n repeat 30 times\n  set front_address to URL of current tab of front_window\n'
        '  if front_address is not "" then return front_address\n  delay 0.1\n end repeat\n return ""\nend tell',
        CURRENT_TAB_TIMEOUT_IN_SECONDS,
    )]


def test_navigate_new_tab_returns_the_address_the_front_tab_shows() -> None:
    runner = FakeRunner(stdout="about:blank\n")

    assert navigate_new_tab(CHROME, URL, "chromium", run=runner) == "about:blank"


def test_navigate_new_tab_returns_none_when_no_new_tab_was_read_back() -> None:
    assert navigate_new_tab(CHROME, URL, "chromium", run=FakeRunner(stdout="")) is None
    assert navigate_new_tab(CHROME, URL, "chromium", run=FakeRunner(stdout="\n")) is None
    assert navigate_new_tab(CHROME, URL, "chromium", run=FakeRunner(returncode=1)) is None
    assert navigate_new_tab(CHROME, URL, "chromium", run=FakeRunner(missing=True)) is None


@pytest.mark.parametrize("control", ["\n", "\r", "\x00"])
def test_navigate_new_tab_refuses_controls_without_running_a_script(control: str) -> None:
    runner = FakeRunner()

    assert navigate_new_tab(f"/Applications/Chrome{control}.app", URL, "chromium", run=runner) is None
    assert navigate_new_tab(CHROME, f"{URL}{control}", "safari", run=runner) is None
    assert runner.calls == []


def test_is_chromium_loading_escapes_application_names_and_reads_true() -> None:
    runner = FakeRunner(stdout="true\n")

    loading = is_chromium_loading('/Applications/Browser "Pro".app', run=runner)

    assert loading is True
    assert runner.calls == [(
        'tell application "Browser \\"Pro\\"" to get loading of active tab of front window',
        LOADING_TIMEOUT_IN_SECONDS,
    )]


@pytest.mark.parametrize("stdout, returncode, expected", [
    ("true", 0, True), ("false", 0, False), ("true", 1, False), ("", 0, False),
])
def test_is_chromium_loading_accepts_only_a_clean_true_answer(
        stdout: str, returncode: int, expected: bool) -> None:
    assert is_chromium_loading(CHROME, run=FakeRunner(stdout, returncode)) is expected


def test_a_missing_or_failing_chromium_runner_answers_not_loading() -> None:
    assert is_chromium_loading(CHROME, run=FakeRunner(missing=True)) is False
    assert is_chromium_loading(CHROME, run=FakeRunner(error=OSError("unavailable"))) is False


@pytest.mark.parametrize("control", ["\n", "\r", "\x00", "\t", "\x7f"])
def test_window_script_never_produces_a_script_for_control_characters(control: str) -> None:
    frame = [0.0, 33.0, 1512.0, 862.0]

    assert window_script(f"Chrome{control}quit", "chromium", frame, "Title", URL) == ""
    assert window_script("Chrome", "chromium", frame, f"Title{control}quit", URL) == ""
    assert window_script("Chrome", "chromium", frame, "Title", f"{URL}{control}") == ""


@pytest.mark.parametrize("control", ["\n", "\r", "\x00"])
def test_navigate_current_tab_refuses_controls_without_running_a_script(control: str) -> None:
    runner = FakeRunner()

    unsafe_path = f"/Applications/Chrome{control}.app"
    unsafe_url = f"{URL}{control}"

    assert navigate_current_tab(unsafe_path, URL, "chromium", run=runner) is None
    assert navigate_current_tab(CHROME, unsafe_url, "safari", run=runner) is None
    assert runner.calls == []


@pytest.mark.parametrize("control", ["\n", "\r", "\x00"])
def test_is_chromium_loading_refuses_controls_without_running_a_script(control: str) -> None:
    runner = FakeRunner(stdout="true")

    assert is_chromium_loading(f"/Applications/Chrome{control}.app", run=runner) is False
    assert runner.calls == []


def test_navigate_current_tab_returns_none_when_the_browser_refuses() -> None:
    assert navigate_current_tab(CHROME, URL, "chromium",
                                run=FakeRunner(returncode=1)) is None
    assert navigate_current_tab(CHROME, URL, "chromium",
                                run=FakeRunner(missing=True)) is None


def test_window_script_escapes_quotes_and_backslashes_in_user_text() -> None:
    script = window_script('Chrome "Pro" \\', "chromium", FRAME,
                           'Say "hi" \\', 'https://example.com/"\\')

    assert script.startswith('tell application "Chrome \\"Pro\\" \\\\"\n')
    assert '"Say \\"hi\\" \\\\" starts with its_title' in script
    assert 'to "https://example.com/\\"\\\\"' in script


def test_run_window_script_accepts_only_a_clean_ok_answer() -> None:
    runner = FakeRunner(stdout="ok\n")

    assert run_window_script("return \"ok\"", run=runner) is True
    assert runner.calls == [("return \"ok\"", WINDOW_SCRIPT_TIMEOUT_IN_SECONDS)]

    assert run_window_script("return \"ok\"", run=FakeRunner("ok", 1)) is False
    assert run_window_script("return \"ok\"", run=FakeRunner("no")) is False
    assert run_window_script("return \"ok\"", run=FakeRunner(missing=True)) is False


def test_run_window_script_refuses_empty_scripts_and_runner_failures() -> None:
    runner = FakeRunner(stdout="ok")

    assert run_window_script("", run=runner) is False
    assert run_window_script(" \n ", run=runner) is False
    assert runner.calls == []
    assert run_window_script("return \"ok\"",
                             run=FakeRunner(error=subprocess.TimeoutExpired("osascript", 8))) is False
