from __future__ import annotations

import threading
from collections.abc import Sequence

from runtime.judge.chain import FallbackJudge
from runtime.judge.local import LocalJudge
from runtime.judge.questions import task_done
from runtime.judge.schema import Answer, Evidence, Judge, JudgeError, Question
from runtime.judge.settings import JudgeSettings
from runtime.judging.core import Judging
from runtime.judging.desk import Desk
from runtime.session_types import Report

DONE_WAIT_IN_SECONDS = 2.5
TIMEOUT_IN_SECONDS = 0.2
MODEL_A = "vendor:model-a"
MODEL_B = "vendor:model-b"


class Reader:
    def __init__(self, settings: JudgeSettings) -> None:
        """Hand the desk whatever settings the test has put here now."""
        self.settings = settings

    def __call__(self) -> JudgeSettings:
        return self.settings


class FailingJudge:
    name = "failing"

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        raise JudgeError("the model judge could not answer")


class HeldJudge:
    name = "held"

    def __init__(self) -> None:
        """Answer only once the test lets the request through."""
        self.release = threading.Event()

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        self.release.wait(5.0)

        return [Answer(name=questions[0].name, probability=0.5, backend=self.name)]


def judging_for(judge: Judge, settings: JudgeSettings) -> Judging:
    return Judging(judge, settings, DONE_WAIT_IN_SECONDS)


def ask(judging: Judging) -> float | None:
    return judging.probability(task_done(), Evidence(text="x"), TIMEOUT_IN_SECONDS)


def test_turning_the_judge_off_returns_none_from_the_next_question() -> None:
    reader = Reader(JudgeSettings(enabled=True))
    desk = Desk(object(), settings=reader)
    first = desk.judge()
    assert first is not None
    ask(first)

    reader.settings = JudgeSettings(enabled=False)

    assert desk.judge() is None


def test_turning_the_judge_on_builds_one_for_the_next_question() -> None:
    reader = Reader(JudgeSettings(enabled=False))
    desk = Desk(object(), settings=reader)

    assert desk.judge() is None

    reader.settings = JudgeSettings(enabled=True)
    built = desk.judge()

    assert built is not None
    assert ask(built) is None


def test_a_judge_built_after_a_settings_change_keeps_the_checking_listener() -> None:
    reader = Reader(JudgeSettings(enabled=False))
    desk = Desk(object(), settings=reader)
    told: list[bool] = []
    desk.on_checking = told.append
    assert desk.judge() is None

    reader.settings = JudgeSettings(enabled=True)
    built = desk.judge()

    assert built is not None
    ask(built)
    assert told == [True, False]


def test_a_model_change_rebuilds_the_judge() -> None:
    reader = Reader(JudgeSettings(enabled=True, model=MODEL_A))
    desk = Desk(object(), settings=reader)
    first = desk.judge()
    assert first is not None
    ask(first)

    reader.settings = JudgeSettings(enabled=True, model=MODEL_B)
    second = desk.judge()

    assert second is not None and second is not first


def test_the_counters_keep_counting_across_a_rebuild() -> None:
    reader = Reader(JudgeSettings(enabled=True, model=MODEL_A))
    desk = Desk(object(), settings=reader)
    first = desk.judge()
    assert first is not None
    ask(first)

    reader.settings = JudgeSettings(enabled=True, model=MODEL_B)
    second = desk.judge()
    assert second is not None
    ask(second)

    report = Report(lang="en", transcript="x")
    desk.record(report)

    assert report.judge_calls == 2
    assert report.judge_ms >= 0.0


def test_the_counters_survive_turning_the_judge_off_and_on() -> None:
    reader = Reader(JudgeSettings(enabled=True, model=MODEL_A))
    desk = Desk(object(), settings=reader)
    first = desk.judge()
    assert first is not None
    ask(first)

    reader.settings = JudgeSettings(enabled=False)
    assert desk.judge() is None

    reader.settings = JudgeSettings(enabled=True, model=MODEL_A)
    second = desk.judge()
    assert second is not None
    ask(second)

    report = Report(lang="en", transcript="x")
    desk.record(report)

    assert report.judge_calls == 2


def test_the_fallback_count_carries_across_a_rebuild() -> None:
    settings = JudgeSettings(enabled=True, model=MODEL_A)
    reader = Reader(settings)
    judging = judging_for(FallbackJudge(primary=FailingJudge(), fallback=LocalJudge()), settings)
    desk = Desk(object(), judging, settings=reader)
    ask(judging)

    reader.settings = JudgeSettings(enabled=True, model=MODEL_B)
    rebuilt = desk.judge()

    report = Report(lang="en", transcript="x")
    desk.record(report)

    assert rebuilt is not None and rebuilt is not judging
    assert report.judge_calls == 1
    assert report.judge_fallbacks == 1


def test_a_question_in_flight_finishes_when_the_settings_change() -> None:
    settings = JudgeSettings(enabled=True, model=MODEL_A)
    reader = Reader(settings)
    held = HeldJudge()
    judging = judging_for(held, settings)
    desk = Desk(object(), judging, settings=reader)
    answers: list[float | None] = []

    worker = threading.Thread(target=lambda: answers.append(ask(judging)))
    worker.start()
    reader.settings = JudgeSettings(enabled=True, model=MODEL_B)
    rebuilt = desk.judge()
    held.release.set()
    worker.join(5.0)

    assert rebuilt is not None and rebuilt is not judging
    assert answers == [0.5]
