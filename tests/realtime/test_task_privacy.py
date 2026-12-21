from __future__ import annotations

import pytest

from runtime.realtime.task import TaskOutcome, TaskState, outcome_of
from runtime.session_types import Report


@pytest.mark.parametrize("answer,note", [
    ("private field contents", ""),
    ("", "private window contents"),
    ("private field contents", "private window contents"),
])
def test_finished_report_without_provenance_withholds_text(answer: str, note: str) -> None:
    report = Report(lang="en", transcript="work", finished=True, answer=answer, note=note)

    outcome = outcome_of(report)

    assert outcome == TaskOutcome(TaskState.DONE)
