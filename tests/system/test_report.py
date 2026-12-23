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
