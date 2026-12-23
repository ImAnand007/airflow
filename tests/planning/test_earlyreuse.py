from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event, Timer

from runtime.axtree import Snapshot
from runtime.judge.schema import Answer, JudgeError
from runtime.judge.settings import JudgeSettings
from runtime.judging.core import Judging
from runtime.judging.early import EarlyDone
from runtime.judging.evidence import EvidenceRequest
from runtime.look import Picture
from runtime.session_types import Report
from tests.planning.test_judging_completion import DONE_WAIT_IN_SECONDS, Judge, JudgedBoard
from tests.planning.test_judging_early import AnsweredJudge, GatedPlanner
from tests.planning.test_longtask import Planner

EARLY_WAIT_IN_SECONDS = 0.2
LONG_WAIT_IN_SECONDS = 5.0
SHORT_WAIT_IN_SECONDS = 0.02
EARLY_QUESTION = ("task_done", EARLY_WAIT_IN_SECONDS)
COMPLETION_QUESTION = ("task_done", DONE_WAIT_IN_SECONDS)


class UnreachableEarlyJudge(Judge):
    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Fail the early question and answer the completion check."""
        answers = super().decide(questions, evidence, timeout_in_seconds)
        if timeout_in_seconds == EARLY_WAIT_IN_SECONDS:
            raise JudgeError("too late")

        return answers


class HeldEarlyJudge(Judge):
    def __init__(self, probabilities: dict[str, float]) -> None:
        super().__init__(probabilities)
        self.release = Event()

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Hold the early question until the test releases it and answer the completion check at once."""
        answers = super().decide(questions, evidence, timeout_in_seconds)
        if timeout_in_seconds != DONE_WAIT_IN_SECONDS:
            self.release.wait(LONG_WAIT_IN_SECONDS)

        return answers


def gated_session(replies: list[str], probability: float) -> JudgedBoard:
    judge = AnsweredJudge({"task_done": probability})
    planner = GatedPlanner(replies)
    planner.gate = judge.answered

    return JudgedBoard(planner, judge, rounds=4)


def request_for(report: Report) -> EvidenceRequest:
    return EvidenceRequest(report, Snapshot(app={}, elements=[]), Picture("data:image/jpeg;base64,AAAA", 1, 6, 4, 1.0))


@contextmanager
def held_question(done_wait_in_seconds: float) -> Iterator[tuple[EarlyDone, EvidenceRequest, Event]]:
    judge = HeldEarlyJudge({"task_done": 0.4})
    settings = JudgeSettings(timeout_ms=LONG_WAIT_IN_SECONDS * 1e3)
    request = request_for(Report(lang="en", transcript="play a game"))
    early = EarlyDone(Judging(judge, settings, done_wait_in_seconds), request).start()
    try:
        yield early, request, judge.release
    finally:
        judge.release.set()


def test_a_lone_done_uses_the_early_answer_instead_of_asking_again() -> None:
    session = gated_session(["press #1", "done"], 0.5)

    report = session.handle("play a game", "en")

    assert report.finished and not report.early_done
    assert session.judging.judge().judge.asked == [EARLY_QUESTION]
    assert report.judge_calls == 1 and report.judge_objections == 0


def test_a_low_early_answer_sends_a_lone_done_back_once() -> None:
    session = gated_session(["press #1", "done", "done"], 0.1)

    report = session.handle("play a game", "en")

    assert report.finished
    assert session.judging.judge().judge.asked == [EARLY_QUESTION]
    assert report.judge_objections == 1 and report.judge_overruled == 1


def test_an_action_before_the_done_asks_a_new_question() -> None:
    session = gated_session(["press #1", "copy #2\ndone"], 0.5)

    report = session.handle("play a game", "en")

    assert report.finished and session.ex.ran == ["press #1", "copy #2"]
    assert session.judging.judge().judge.asked == [EARLY_QUESTION, COMPLETION_QUESTION]


def test_a_failed_early_check_asks_the_completion_question() -> None:
    judge = UnreachableEarlyJudge({"task_done": 0.1})
    session = JudgedBoard(Planner(["press #1", "done", "done"]), judge, rounds=4)

    report = session.handle("play a game", "en")

    assert judge.asked == [EARLY_QUESTION, COMPLETION_QUESTION]
    assert report.finished and report.judge_objections == 1


def test_a_late_early_check_asks_the_completion_question() -> None:
    judge = HeldEarlyJudge({"task_done": 0.1})
    session = JudgedBoard(Planner(["press #1", "done", "done"]), judge, rounds=4)

    report = session.handle("play a game", "en")
    judge.release.set()

    assert judge.asked == [EARLY_QUESTION, COMPLETION_QUESTION]
    assert report.finished and report.judge_objections == 1


def test_an_answer_still_in_flight_is_waited_for() -> None:
    with held_question(LONG_WAIT_IN_SECONDS) as (early, request, release):
        Timer(SHORT_WAIT_IN_SECONDS, release.set).start()

        assert early.answer_for(request).probability == 0.4


def test_the_wait_for_an_answer_is_bounded_by_the_completion_limit() -> None:
    with held_question(SHORT_WAIT_IN_SECONDS) as (early, request, release):
        started = time.monotonic()

        assert early.answer_for(request) is None
        assert not release.is_set() and time.monotonic() - started < LONG_WAIT_IN_SECONDS / 2


def test_an_answer_belongs_only_to_the_evidence_it_was_given_for() -> None:
    with held_question(LONG_WAIT_IN_SECONDS) as (early, request, release):
        release.set()
        other = request_for(request.report)

        assert early.answer_for(EvidenceRequest(request.report, request.snapshot, request.picture)).probability == 0.4
        assert early.answer_for(EvidenceRequest(request.report, other.snapshot, request.picture)) is None
        assert early.answer_for(EvidenceRequest(request.report, request.snapshot, other.picture)) is None

        request.report.actions.append({"line": "copy #2", "status": "done"})

        assert early.answer_for(request) is None
