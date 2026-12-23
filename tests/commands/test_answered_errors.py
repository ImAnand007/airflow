from __future__ import annotations

import pytest

from runtime.executor import DONE, FAILED
from runtime.live_results import _error_to_tell
from runtime.progress.messages import UNVERIFIED
from runtime.session_types import Report
from runtime.taskends import IDLE

NOTHING_MORE = IDLE.format(n=3)
FAILURE = "the control could not be pressed"


def ended(said: str, language: str, error: str, answer: str = "Eight.", status: str = DONE) -> Report:
    report = Report(lang=language, transcript=said)
    report.answer, report.error = answer, error
    report.actions = [{"line": "scroll down", "status": status}]

    return report


@pytest.mark.parametrize(("said", "language"), [
    ("how many clouds does this page describe?", "en"), ("¿cuántas nubes describe esta página?", "es")])
@pytest.mark.parametrize("error", [NOTHING_MORE, UNVERIFIED])
def test_a_question_that_was_answered_ends_with_its_answer_alone(said: str, language: str, error: str) -> None:
    assert _error_to_tell(ended(said, language, error)) == ""


@pytest.mark.parametrize("report", [
    ended("sort the messages and tell me how many are left", "en", UNVERIFIED),
    ended("how many clouds are there?", "en", NOTHING_MORE, answer=""),
    ended("how many clouds are there?", "en", NOTHING_MORE, status=FAILED),
    ended("how many clouds are there?", "en", FAILURE),
])
def test_any_other_end_keeps_its_error(report: Report) -> None:
    assert _error_to_tell(report) == report.error
