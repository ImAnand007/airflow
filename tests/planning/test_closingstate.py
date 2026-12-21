from __future__ import annotations

from runtime.closing import CLOSE, DEFAULT_UNFINISHED, closing_answer
from runtime.session_types import Report
from runtime.safety import StopFlag
from tests.support.closing_fakes import Closed, Stopping, closing


def test_a_report_stopped_by_a_closed_window_is_not_asked_for_a_closing_answer() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", stopped=True, error="the window closed")

    closing_answer(closing(brain, report))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED


def test_an_answer_written_after_the_request_was_stopped_is_not_published() -> None:
    stop = StopFlag()
    brain = Stopping(stop)
    report = Report(lang="en", transcript="do it", error="boom")

    closing_answer(closing(brain, report, stop=stop))

    assert report.answer == DEFAULT_UNFINISHED


def test_the_closing_call_is_given_the_page_text_read_during_the_task() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", error="boom")

    closing_answer(closing(brain, report, notes=["the value is twelve"]))

    assert brain.turns[0]["transcript"].endswith(CLOSE)
    assert brain.notes == ["the value is twelve"]
