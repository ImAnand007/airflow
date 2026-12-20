from __future__ import annotations

from collections.abc import Sequence

from runtime.judge.chain import FallbackJudge
from runtime.judge.local import LocalJudge
from runtime.judge.questions import task_done
from runtime.judge.schema import Answer, Evidence, Judge, JudgeError
from runtime.judge.settings import JudgeSettings
from runtime.judging.core import Judging
from runtime.judging.desk import Desk
from runtime.session_types import Report

DONE_WAIT_IN_SECONDS = 2.5
TIMEOUT_IN_SECONDS = 0.2
FALLBACK_REASON = "the model judge could not answer"


class FailingJudge:
    name = "failing"

    def decide(self, questions: Sequence, evidence: Evidence, timeout_in_seconds: float) -> list[Answer]:
        raise JudgeError(FALLBACK_REASON)


def _judging(judge: Judge) -> Judging:
    return Judging(judge, JudgeSettings(), DONE_WAIT_IN_SECONDS)


def test_the_judging_counts_a_fallback_and_keeps_its_reason() -> None:
    judging = _judging(FallbackJudge(primary=FailingJudge(), fallback=LocalJudge()))

    probability = judging.probability(task_done(), Evidence(text="x"), TIMEOUT_IN_SECONDS)

    assert probability is None
    assert judging.calls == 1
    assert judging.fallbacks == 1
    assert judging.last_fallback_reason == FALLBACK_REASON


def test_a_local_judge_reports_no_fallback() -> None:
    judging = _judging(LocalJudge())

    judging.probability(task_done(), Evidence(text="x"), TIMEOUT_IN_SECONDS)

    assert judging.calls == 1
    assert judging.fallbacks == 0
    assert judging.last_fallback_reason == ""


def test_a_report_carries_the_judge_fallbacks() -> None:
    judging = _judging(FallbackJudge(primary=FailingJudge(), fallback=LocalJudge()))
    desk = Desk(object(), judging)
    report = Report(lang="en", transcript="x")

    judging.probability(task_done(), Evidence(text="x"), TIMEOUT_IN_SECONDS)
    desk.record(report)

    assert report.judge_calls == 1
    assert report.judge_fallbacks == 1
