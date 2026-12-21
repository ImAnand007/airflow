from __future__ import annotations

from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.judging.completion import Completion, should_replan
from runtime.judging.evidence import EvidenceRequest
from runtime.progress.tracker import UNVERIFIED, Progress
from runtime.session_types import Report
from tests.planning.test_finishguard import FieldBoard
from tests.planning.test_judging_completion import JudgedBoard
from tests.planning.test_judging_early import AnsweredJudge, GatedPlanner


def receipt(line: str, status: str) -> dict[str, object]:
    return {"line": line, "status": status, "detail": "", "ms": 0.0, "t": 0.0}


class CheckboxBoard(JudgedBoard):
    def _read_front(self, heard: object) -> Snapshot:
        box = Element(1, "AXCheckBox", "checkbox", "Accept", handle="a")

        return Snapshot(app={"name": "Notes", "bundle_id": "com.example.notes", "pid": 7}, elements=[box])


def test_a_stale_receipt_after_a_success_needs_a_fresh_replan() -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.extend((receipt("press #1", "done"), receipt("press #2", "stale")))
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_a_fresh_replan_does_not_hide_a_failure_after_a_stale_receipt() -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.extend((receipt("press #1", "done"), receipt("press #2", "stale"),
                           receipt("press #3", "failed")))
    report.has_fresh_replan = True
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_a_stopped_report_is_not_marked_finished_by_a_done() -> None:
    report = Report(lang="en", transcript="do it", stopped=True)
    report.actions.append(receipt("press #1", "done"))

    assert not should_replan(Completion(None, EvidenceRequest(report)), None)
    assert report.stopped and not report.finished and not report.error


def test_an_existing_error_is_preserved_when_a_done_is_refused() -> None:
    report = Report(lang="en", transcript="do it", error="the app stopped answering")
    report.actions.append(receipt("press #1", "done"))

    assert not should_replan(Completion(None, EvidenceRequest(report)), None)
    assert report.error == "the app stopped answering" and not report.finished


def test_a_done_without_a_judge_requires_an_edit_to_be_read_back() -> None:
    field = Element(1, "AXTextField", "textfield", "Name", value="Original", handle="a")
    snapshot = Snapshot(app={"pid": 7}, elements=[field])
    report = Report(lang="en", transcript="rename the field")
    report.actions.append(receipt('type #1 "Revised"', "done"))
    progress = Progress(report, [], None)
    progress.observe(snapshot)
    progress.applied(Action("type", target=1, text="Revised"), snapshot)
    progress.observe(snapshot)
    completion = Completion(progress, EvidenceRequest(report))

    assert should_replan(completion, None)
    assert progress.has_pending_edits and not report.finished and not report.error
    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_an_early_judge_without_progress_cannot_finish_an_unverified_edit() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(['type #1 "Revised"', "press #2"])
    planner.gate = judge.answered
    session = FieldBoard(planner, judge, rounds=2)
    session.ex.dry_run = True

    report = session.handle("rename the field", "en")

    assert not report.finished and not report.early_done
    assert "press #2" in session.ex.ran


def test_an_early_judge_without_progress_cannot_finish_a_toggle_press() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(["press #1", "press #2"])
    planner.gate = judge.answered
    session = CheckboxBoard(planner, judge, rounds=2)
    session.ex.dry_run = True

    report = session.handle("turn on accept", "en")

    assert not report.finished and not report.early_done
    assert "press #2" in session.ex.ran


def test_an_early_judge_without_progress_can_finish_after_a_plain_press() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(["press #1", "press #2"])
    planner.gate = judge.answered
    session = JudgedBoard(planner, judge, rounds=3)
    session.ex.dry_run = True

    report = session.handle("play a game", "en")

    assert report.finished and report.early_done
    assert session.ex.ran == ["press #1"]
