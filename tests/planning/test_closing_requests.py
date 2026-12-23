from __future__ import annotations

import pytest

from runtime import target
from runtime.asking import asks_only_to_close
from runtime.chain import ends_for_closed_window
from runtime.executor import DONE, FAILED
from runtime.lang import available
from runtime.session_types import Report


@pytest.mark.parametrize(("said", "language", "is_only_that"), [
    ("Close it without saving.", "en", True), ("cerralo sin guardar", "es", True), ("Cerrá esta nota", "es", True),
    ("close it and open Notes", "en", False), ("cerrá la nota y abrí otra", "es", False), ("send the mail", "en", False),
])
def test_a_request_that_only_closes_something_is_known(said: str, language: str, is_only_that: bool) -> None:
    assert asks_only_to_close(said, language) is is_only_that


def test_a_language_with_no_list_of_commands_says_no() -> None:
    assert [language for language in available() if asks_only_to_close("zzz", language)] == []


@pytest.fixture
def closed_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(target, "_CLOSED", True)


def after(said: str, status: str) -> Report:
    report = Report(lang="en", transcript=said)
    report.actions = [{"line": "press #6", "status": status}]
    assert ends_for_closed_window(report)

    return report


def test_a_window_that_was_to_be_closed_ends_the_request_well(closed_window: None) -> None:
    report = after("Close it without saving.", DONE)

    assert report.finished and not report.stopped and not report.error


@pytest.mark.parametrize(("said", "status"), [("Close it without saving.", FAILED), ("Send the mail", DONE)])
def test_a_window_that_closed_by_itself_still_stops_the_request(closed_window: None, said: str, status: str) -> None:
    report = after(said, status)

    assert report.stopped and report.error == target.WINDOW_CLOSED and not report.finished
