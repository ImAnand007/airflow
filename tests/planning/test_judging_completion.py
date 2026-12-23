from __future__ import annotations

from runtime.judge.questions import task_done
from runtime.judge.schema import Answer, Evidence, JudgeError
from runtime.judge.settings import JudgeSettings
from runtime.judging.answer import model_answer
from runtime.judging.completion import NOT_DONE
from runtime.judging.core import Judging, build
from runtime.judging.desk import Desk
from tests.planning.test_longtask import BoardSession, Planner

DONE_WAIT_IN_SECONDS = 2.5


class Judge:
    name = "fake"

    def __init__(self, probabilities: dict[str, float], backend: str = "fake") -> None:
        self.probabilities = dict(probabilities)
        self.backend = backend
        self.asked: list[tuple[str, float]] = []

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Answer the first question with the probability the test scripted for its name."""
        question = questions[0]
        self.asked.append((question.name, timeout_in_seconds))

        return [Answer(name=question.name, probability=self.probabilities.get(question.name),
                       backend=self.backend)]


def judging_for(judge: Judge) -> Judging:
    settings = JudgeSettings(timeout_ms=200.0, done_threshold=0.7, early_done_threshold=0.9)

    return Judging(judge, settings, DONE_WAIT_IN_SECONDS)


class JudgedBoard(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))

    def _write(self, report) -> None:
        self.judging.record(report)


def test_a_done_sent_back_by_the_judge_is_accepted_on_the_second_declaration() -> None:
    planner = Planner(["done", "done"])
    judge = Judge({"task_done": 0.2})
    session = JudgedBoard(planner, judge, rounds=2)

    report = session.handle("play a game", "en")

    assert report.finished
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert all(any(NOT_DONE in line for line in turn["history"]) for turn in planner.turns[1:])
    assert report.judge_objections == 1 and report.judge_overruled == 1


def test_a_done_with_no_visible_goal_is_accepted_at_the_threshold() -> None:
    planner = Planner(["done"])
    judge = Judge({"task_done": 0.7})
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert report.finished and len(planner.turns) == 1
    assert report.judge_calls == 1 and report.judge_ms >= 0.0


def test_without_a_model_judge_a_done_keeps_the_answer_of_the_tracker() -> None:
    planner = Planner(["done"])
    judge = Judge({"task_done": 0.5}, backend="local")
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert report.finished and len(planner.turns) == 1


def test_a_visible_goal_is_decided_by_the_tracker_and_not_the_judge() -> None:
    planner = Planner(["done", "done"])
    judge = Judge({"task_done": 0.99})
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("Press add until the counter says 12", "en")

    assert not report.finished and judge.asked == []


def test_the_completion_check_waits_the_longer_done_timeout() -> None:
    planner = Planner(["done"])
    judge = Judge({"task_done": 0.8})
    session = JudgedBoard(planner, judge, rounds=3)

    session.handle("play a game", "en")

    assert judge.asked == [("task_done", DONE_WAIT_IN_SECONDS)]


class FailingJudge(Judge):
    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Fail the way a model that answers too late fails."""
        raise JudgeError("too late")


def test_a_local_answer_is_not_a_verdict() -> None:
    told = Answer("task_done", probability=0.5, backend="fake")

    assert model_answer([Answer("task_done", probability=0.5, backend="local")], "task_done") is None
    assert model_answer([told], "task_done") is told
    assert model_answer([Answer("task_done", backend="fake")], "task_done") is None
    assert model_answer([], "task_done") is None


def test_a_judge_that_fails_answers_nothing_and_is_still_counted() -> None:
    judging = judging_for(FailingJudge({}))

    assert judging.probability(task_done(), Evidence(), 0.2) is None
    assert judging.calls == 1 and judging.milliseconds >= 0.0


def test_no_judge_is_built_when_the_judge_is_off() -> None:
    assert build(Planner(["done"]), JudgeSettings(enabled=False)) is None
