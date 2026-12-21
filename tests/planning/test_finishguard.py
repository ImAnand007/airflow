from __future__ import annotations

import pytest

from runtime.axtree import Element, Snapshot
from runtime.executor import Result
from runtime.historyprivacy import PlannerHistory
from runtime.judging.completion import Completion, should_replan
from runtime.judging.evidence import EvidenceRequest
from runtime.longtask import Budget
from runtime.planner import Call
from runtime.progress.tracker import UNVERIFIED, Progress
from runtime.safety import StopFlag
from runtime.session_types import Report
from runtime.taskends import DEFAULT_UNFINISHED, Closing, closing_answer
from tests.planning.test_judging_completion import Judge, JudgedBoard, judging_for
from tests.planning.test_judging_early import AnsweredJudge, GatedPlanner
from tests.planning.test_longtask import Planner
from tests.support.longtask_fakes import BoardSession, Hands


class Failing(Hands):
    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result("failed", action.line(), detail="no such element")


class FailingSecond(Hands):
    def run(self, action, snap, lang, wait=True) -> Result:
        self.ran.append(action.line())
        if action.line() == "press #2":
            return Result("failed", action.line(), detail="no such element")
        return Result("done", action.line())


class FieldBoard(JudgedBoard):
    def _read_front(self, heard: object) -> Snapshot:
        field = Element(1, "AXTextField", "textfield", "Name", value="Original", handle="a")

        return Snapshot(app={"name": "Notes", "bundle_id": "com.example.notes", "pid": 7}, elements=[field])


class Closed:
    cloud = True
    sees_content = True

    def __init__(self) -> None:
        self.turns: list[dict[str, object]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang, transcript, snap, history, notes=None):
        self.turns.append({"snap": snap, "history": list(history), "transcript": transcript})
        self.last = Call(provider="fake", model="fake")

        return iter(())


def test_an_early_judge_cannot_finish_after_a_failed_action() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(["press #1", "press #2"])
    planner.gate = judge.answered
    session = JudgedBoard(planner, judge, rounds=3)
    session.ex = Failing()

    report = session.handle("play a game", "en")

    assert not report.finished and not report.early_done


@pytest.mark.parametrize("status", ["failed", "stale", "refused"])
def test_a_done_with_no_progress_cannot_finish_after_an_action_that_did_not_run(status: str) -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": status, "detail": "", "ms": 0.0, "t": 0.0})
    report.refused = status == "refused"
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished
    assert report.error == ("" if status == "refused" else UNVERIFIED)


@pytest.mark.parametrize("status", ["failed", "stale", "skipped"])
def test_a_done_after_a_success_and_a_failed_last_action_is_not_success(status: str) -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "done", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions.append({"line": "press #2", "status": status, "detail": "", "ms": 0.0, "t": 0.0})
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished
    assert report.error == UNVERIFIED


def test_a_fresh_replan_after_a_stale_drop_following_a_success_allows_done() -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "done", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions.append({"line": "press #2", "status": "stale", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions_at_fresh_replan = 2
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert report.finished and not report.error


@pytest.mark.parametrize("status", ["failed", "skipped"])
def test_a_fresh_replan_does_not_clear_a_retried_receipt_that_did_not_succeed(status: str) -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "done", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions.append({"line": "press #2", "status": status, "detail": "", "ms": 0.0, "t": 0.0})
    report.actions_at_fresh_replan = 2
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_a_fresh_replan_after_only_stale_lines_without_success_is_not_success() -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "stale", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions_at_fresh_replan = 1
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


@pytest.mark.parametrize("status", ["dry_run", "noop"])
def test_a_stale_drop_does_not_count_dry_or_noop_work_as_concrete_success(status: str) -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": status, "detail": "", "ms": 0.0, "t": 0.0})
    report.actions.append({"line": "press #2", "status": "stale", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions_at_fresh_replan = 2
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_a_stale_line_after_the_latest_fresh_replan_is_not_recovered() -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "done", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions.append({"line": "press #2", "status": "stale", "detail": "", "ms": 0.0, "t": 0.0})
    report.actions_at_fresh_replan = 2
    report.actions.append({"line": "press #3", "status": "stale", "detail": "", "ms": 0.0, "t": 0.0})
    completion = Completion(None, EvidenceRequest(report))

    assert not should_replan(completion, None)
    assert not report.finished and report.error == UNVERIFIED


def test_a_failed_action_after_a_success_is_not_cleared_by_a_fresh_replan() -> None:
    planner = Planner(["press #1", "press #2", "done"])
    session = BoardSession(planner)
    session.ex = FailingSecond()

    report = session.handle("do the thing", "en")

    assert session.ex.ran == ["press #1", "press #2"]
    assert report.actions_at_fresh_replan == len(report.actions)
    assert not report.finished and report.error == UNVERIFIED


@pytest.mark.parametrize("backend", ["fake", "local"])
def test_a_declared_done_after_a_failed_action_is_not_success(backend: str) -> None:
    report = Report(lang="en", transcript="do it")
    report.actions.append({"line": "press #1", "status": "failed", "detail": "", "ms": 0.0, "t": 0.0})
    progress = Progress(report, [], None)
    judging = judging_for(Judge({"task_done": 0.99}, backend=backend))

    assert not should_replan(Completion(progress, EvidenceRequest(report)), judging)
    assert not report.finished and report.error == UNVERIFIED


def test_a_judge_cannot_finish_an_unverified_edit() -> None:
    judge = Judge({"task_done": 0.99})
    planner = Planner(['type #1 "Revised"', "done", "done"])
    session = FieldBoard(planner, judge, rounds=3)

    report = session.handle("rename the field", "en")

    assert not report.finished and report.error == UNVERIFIED


def test_a_private_closing_answer_does_not_receive_the_screen() -> None:
    brain = Closed()
    snapshot = Snapshot(app={"name": "Notes"}, texts=["the secret note"],
                        elements=[Element(1, "AXStaticText", "text", "the secret note")])
    report = Report(lang="en", transcript="do it", error="boom")
    closing = Closing(brain, report, PlannerHistory([], controls=False), True, snapshot,
                      Budget(4, 4, long=True), StopFlag(), None, None, lambda report: None)

    closing_answer(closing)

    sent = brain.turns[0]["snap"]
    assert sent.elements == [] and sent.texts == []


def test_a_stopped_task_is_not_asked_for_a_closing_answer() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", error="the window closed", stopped=True)

    closing = Closing(brain, report, PlannerHistory([], controls=False), False, None,
                      Budget(4, 4, long=True), StopFlag(), None, None, lambda report: None)

    closing_answer(closing)

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED
