from __future__ import annotations

import pytest

from runtime import __main__ as cli
from runtime.lang import warning_words
from runtime.live import LiveReport


@pytest.mark.parametrize(("key", "is_led"), [("needs_a_model", True), ("needs_a_model_dry_run", False)])
@pytest.mark.parametrize("language", ["es", "en"])
def test_a_request_that_needs_a_model_says_how_to_connect_one_where_there_are_no_settings(
        language: str, key: str, is_led: bool, capsys: pytest.CaptureFixture[str]) -> None:
    report = LiveReport(lang=language, transcript="", error=warning_words(language, key))

    cli.CommandLine([])._show_report(report)

    assert ("python -m runtime --doctor" in capsys.readouterr().out) is is_led


@pytest.mark.parametrize("report", [
    LiveReport(lang="en", answer="12 times 4 is 48"),
    LiveReport(lang="en", actions=[{"line": 'note "12 times 4 is 48"', "status": "done"}]),
])
def test_the_answer_of_a_typed_command_is_printed_where_nothing_else_tells_it(
        report: LiveReport, capsys: pytest.CaptureFixture[str]) -> None:
    cli.CommandLine(["--text", "how much is 12 times 4"])._show_report(report)

    assert "» 12 times 4 is 48" in capsys.readouterr().out


def test_an_answer_that_was_already_printed_while_listening_is_not_printed_again(
        capsys: pytest.CaptureFixture[str]) -> None:
    cli.CommandLine([])._show_report(LiveReport(lang="en", answer="12 times 4 is 48"))

    assert "48" not in capsys.readouterr().out
