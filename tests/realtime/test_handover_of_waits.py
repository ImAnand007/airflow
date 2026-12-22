from __future__ import annotations

from runtime.realtime.task import outcome_of
from runtime.realtime.tools import instructions, table
from runtime.session_types import Report


def test_a_live_conversation_is_told_to_hand_over_what_waits_for_something() -> None:
    task = next(tool for tool in table() if tool.name == "task")

    assert "done on the Mac when something happens that has not happened yet" in " ".join(task.description.split())
    assert "done on the Mac once something happens that has not happened yet" in " ".join(instructions().split())


def test_a_live_conversation_is_told_to_keep_a_question_because_a_task_returns_no_answer() -> None:
    report = Report(lang="en", transcript="tell me when the store opens", answer="At nine.", finished=True)
    task = next(tool for tool in table() if tool.name == "task")

    assert "nine" not in outcome_of(report).detail
    assert "never hand it a question" in " ".join(task.description.split())
