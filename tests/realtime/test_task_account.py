from __future__ import annotations

import pytest

from runtime.closing import record_failure
from runtime.errors import BrainError, OverBudget, Unanswered
from runtime.lang import document
from runtime.realtime.task import TaskOutcome, TaskState, outcome_of
from runtime.session_types import Report

SERVICE_REASON = "service text with a private request"


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("error,phrase", [
    (BrainError(SERVICE_REASON, 401), "account_refused"),
    (BrainError(SERVICE_REASON, 402), "no_credit"),
    (BrainError(SERVICE_REASON, 403), "account_refused"),
    (BrainError(SERVICE_REASON, 429), "rate_limited"),
    (BrainError(SERVICE_REASON, 503), "unanswered"),
    (Unanswered(SERVICE_REASON), "unanswered"),
    (OverBudget(SERVICE_REASON), "over_budget"),
])
def test_a_failed_planner_account_tells_the_conversation_why(language: str, error: BrainError, phrase: str) -> None:
    report = Report(lang=language, transcript="work")
    record_failure(report, error)

    assert outcome_of(report) == TaskOutcome(TaskState.FAILED, document(language)["answers"][phrase])


def test_a_planner_failure_with_no_fixed_reason_keeps_the_service_text_private() -> None:
    report = Report(lang="en", transcript="work")
    record_failure(report, BrainError(SERVICE_REASON, 400))

    assert outcome_of(report) == TaskOutcome(TaskState.FAILED, "the planner did not complete the task")


def test_a_stop_during_a_failed_planner_call_is_still_reported_as_stopped() -> None:
    report = Report(lang="en", transcript="work", stopped=True)
    record_failure(report, BrainError(SERVICE_REASON, 402))

    assert outcome_of(report) == TaskOutcome(TaskState.STOPPED)
