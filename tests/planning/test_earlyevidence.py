from __future__ import annotations

from runtime.axtree import Element, Snapshot
from tests.planning.test_finishguard import FieldBoard
from tests.planning.test_judging_completion import JudgedBoard
from tests.planning.test_judging_early import AnsweredJudge, GatedPlanner


def field_snapshot(value: str, handle: str | None = "a") -> Snapshot:
    field = Element(1, "AXTextField", "textfield", "Name", value=value, handle=handle)

    return Snapshot(app={"name": "Notes", "bundle_id": "com.example.notes", "pid": 7}, elements=[field])


class RevisedFieldBoard(JudgedBoard):
    def _read_front(self, heard: object) -> Snapshot:
        return field_snapshot("Revised" if self.ex.ran else "Original")


class HandlelessFieldBoard(JudgedBoard):
    def _read_front(self, heard: object) -> Snapshot:
        return field_snapshot("Original", handle=None)


def test_an_early_judge_cannot_finish_with_a_pending_edit_after_a_non_edit() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(['type #1 "Revised"', "press #2"])
    planner.gate = judge.answered
    session = FieldBoard(planner, judge, rounds=3)

    report = session.handle("rename the field", "en")

    assert not report.finished and not report.early_done
    assert "press #2" in session.ex.ran


def test_an_early_judge_can_finish_after_a_verified_edit() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(['type #1 "Revised"', "press #2"])
    planner.gate = judge.answered
    session = RevisedFieldBoard(planner, judge, rounds=3)

    report = session.handle("rename the field", "en")

    assert report.finished and report.early_done
    assert session.ex.ran == ['type #1 "Revised"']


def test_an_early_judge_can_finish_after_an_edit_with_no_readback() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(['type #1 "Revised"', "press #2"])
    planner.gate = judge.answered
    session = HandlelessFieldBoard(planner, judge, rounds=3)

    report = session.handle("rename the field", "en")

    assert report.finished and report.early_done
    assert session.ex.ran == ['type #1 "Revised"']
