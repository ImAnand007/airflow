from __future__ import annotations

from runtime.judge.schema import Answer
from runtime.judge.settings import JudgeSettings
from runtime.judging.completion import NOT_DONE
from runtime.judging.core import Judging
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
    settings = JudgeSettings(timeout_ms=200.0, done_threshold=0.7, early_done_threshold=0.9,
                             replan_threshold=0.6)

    return Judging(judge, settings, DONE_WAIT_IN_SECONDS)


class JudgedBoard(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))

    def _write(self, report) -> None:
        self.judging.record(report)


def test_a_done_with_no_visible_goal_is_refused_below_the_threshold() -> None:
    planner = Planner(["done", "done"])
    judge = Judge({"task_done": 0.2})
    session = JudgedBoard(planner, judge, rounds=2)

    report = session.handle("play a game", "en")

    assert not report.finished and report.error
    assert [name for name, _ in judge.asked] == ["task_done", "task_done"]
    assert all(any(NOT_DONE in line for line in turn["history"]) for turn in planner.turns[1:])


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
