from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

from runtime.judge import questions
from runtime.judge.chain import FallbackJudge, LATE_REASON
from runtime.judge.local import LocalJudge
from runtime.judge.schema import Answer, Evidence, JudgeError


class FailingJudge:
    name = "failing"

    def decide(self, questions: Sequence, evidence: Evidence, timeout_in_seconds: float) -> list[Answer]:
        raise JudgeError("the fake judge cannot answer")


class AnsweringJudge:
    name = "primary"

    def decide(self, questions: Sequence, evidence: Evidence, timeout_in_seconds: float) -> list[Answer]:
        return [Answer(name=question.name, probability=0.9, backend=self.name) for question in questions]


class RecordingFallback:
    name = "recording"

    def __init__(self) -> None:
        self.calls = 0

    def decide(self, questions: Sequence, evidence: Evidence, timeout_in_seconds: float) -> list[Answer]:
        self.calls += 1
        return [Answer(name=question.name, probability=0.0, backend=self.name) for question in questions]


class FakeClock:
    def __init__(self, *times: float) -> None:
        self._times = list(times)

    def __call__(self) -> float:
        if len(self._times) > 1:
            return self._times.pop(0)

        return self._times[0]


QUESTION = questions.task_done()


def test_a_failing_primary_falls_back_to_the_local_judge() -> None:
    judge = FallbackJudge(primary=FailingJudge(), fallback=LocalJudge(), clock=time.monotonic)

    answer = judge.decide([QUESTION], Evidence(text="x"), 1.0)[0]

    assert answer.backend == "local"
    assert answer.probability == 0.5


def test_a_late_primary_falls_back_within_the_timeout() -> None:
    clock = FakeClock(0.0, 5.0, 5.0, 5.1)
    judge = FallbackJudge(primary=AnsweringJudge(), fallback=LocalJudge(), clock=clock)

    answer = judge.decide([QUESTION], Evidence(text="x"), 1.0)[0]

    assert answer.backend == "local"
    assert answer.latency_ms == 100.0


def test_an_in_time_primary_is_kept_and_the_fallback_is_not_asked() -> None:
    fallback = RecordingFallback()
    judge = FallbackJudge(primary=AnsweringJudge(), fallback=fallback, clock=FakeClock(0.0, 0.5))

    answer = judge.decide([QUESTION], Evidence(text="x"), 1.0)[0]

    assert answer.backend == "primary"
    assert answer.probability == 0.9
    assert fallback.calls == 0


def test_an_in_time_primary_records_no_fallback() -> None:
    judge = FallbackJudge(primary=AnsweringJudge(), fallback=LocalJudge(), clock=FakeClock(0.0, 0.5))

    judge.decide([QUESTION], Evidence(text="x"), 1.0)

    assert judge.fallbacks == 0
    assert judge.last_fallback_reason == ""


def test_a_failed_primary_records_the_fallback_and_its_reason() -> None:
    judge = FallbackJudge(primary=FailingJudge(), fallback=LocalJudge(), clock=time.monotonic)

    judge.decide([QUESTION], Evidence(text="x"), 1.0)

    assert judge.fallbacks == 1
    assert judge.last_fallback_reason == "the fake judge cannot answer"


def test_a_late_primary_records_the_timeout_as_its_reason() -> None:
    clock = FakeClock(0.0, 5.0, 5.0, 5.1)
    judge = FallbackJudge(primary=AnsweringJudge(), fallback=LocalJudge(), clock=clock)

    judge.decide([QUESTION], Evidence(text="x"), 1.0)

    assert judge.fallbacks == 1
    assert judge.last_fallback_reason == LATE_REASON


def test_the_fallback_answers_keep_question_order() -> None:
    asked = [questions.task_done(), questions.risk(3)]
    judge = FallbackJudge(primary=FailingJudge(), fallback=LocalJudge(), clock=time.monotonic)

    answers = judge.decide(asked, Evidence(text="Delete this file"), 1.0)

    assert [answer.name for answer in answers] == ["task_done", "risk"]
    assert answers[1].score == 2.0


def test_the_chain_answers_the_same_from_many_threads() -> None:
    judge = FallbackJudge(primary=FailingJudge(), fallback=LocalJudge(), clock=time.monotonic)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: judge.decide([QUESTION], Evidence(text="x"), 1.0), range(16)))

    assert all(result[0].backend == "local" for result in results)
