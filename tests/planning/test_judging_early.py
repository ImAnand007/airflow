from __future__ import annotations

import threading
import time

import pytest

from runtime import longtask
from runtime.actions import parse
from runtime.judge.schema import Answer
from runtime.judging.early import start_early
from runtime.judging.evidence import EvidenceRequest
from runtime.planner import Call
from runtime.session_types import Report
from tests.planning.test_judging_completion import Judge, JudgedBoard, judging_for
from tests.planning.test_longtask import BoardSession, Planner


class AnsweredJudge(Judge):
    delay_in_seconds = 0.0

    def __init__(self, probabilities: dict[str, float]) -> None:
        super().__init__(probabilities)
        self.answered = threading.Event()

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Answer and open the gate the planner waits on before its next reply."""
        time.sleep(self.delay_in_seconds)
        answers = super().decide(questions, evidence, timeout_in_seconds)
        self.answered.set()

        return answers


class GatedPlanner(Planner):
    gate: threading.Event | None = None

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        """Replay the next reply, after the judge of the previous round has answered."""
        self.turns.append({"picture": picture, "history": list(history)})
        self.last = Call(provider="fake", model="fake")
        if self.gate is not None and len(self.turns) > 1:
            self.gate.wait(1.0)
            time.sleep(0.02)        # let the judge thread record its verdict before the first action

        yield from parse(self.replies.pop(0) if self.replies else "done")


class ShortLongSession(BoardSession):
    def _budget(self, rounds: int) -> longtask.Budget:
        limits = {"rounds": 4, "pictures": 16, "longest_s": 600, "most_usd": 0.5, "wait_s": 0.25,
                  "most_waits": 3}

        return longtask.Budget(rounds, 16, limits=limits)


def test_an_early_completion_discards_the_next_reply() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(["press #1", "press #2"])
    planner.gate = judge.answered
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert report.finished and report.early_done
    assert session.ex.ran == ["press #1"]
    assert len(planner.turns) == 2


def test_what_comes_in_rounds_is_ended_by_the_planner_and_not_between_two_of_them() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(["press #1", "press #2", "done"])
    planner.gate = judge.answered
    session = JudgedBoard(planner, judge, rounds=4)

    session.handle("each time the box turns green, click", "en")

    assert session.ex.ran == ["press #1", "press #2"]


def test_a_low_early_answer_lets_the_next_reply_run() -> None:
    judge = AnsweredJudge({"task_done": 0.2})
    planner = Planner(["press #1", "press #2"])
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert session.ex.ran == ["press #1", "press #2"]
    assert not report.early_done


def test_a_long_request_never_asks_the_early_question() -> None:
    judge = Judge({"task_done": 0.99})
    planner = Planner(["long\npress #1", "press #2", "press #3", "done"])
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert not report.early_done and report.finished
    assert session.ex.ran == ["press #1", "press #2", "press #3"]


def test_a_planner_wait_in_a_long_request_spends_a_turn() -> None:
    planner = Planner(["long\npress #1", "wait", "press #2", "press #3", "done"])
    session = ShortLongSession(planner)

    report = session.handle("play a game", "en")

    assert session.ex.ran == ["press #1", "press #2", "press #3"]
    assert not report.finished
    assert len(planner.turns) == 5


@pytest.mark.parametrize(("transcript", "is_finished"), [("make the title bold", False), ("turn on bold", True)])
def test_an_early_completion_never_ends_a_format_that_missed_the_text_it_is_for(transcript: str, is_finished: bool) -> None:
    report = Report(lang="en", transcript=transcript)
    report.actions = [{"line": "press #4", "status": "done", "kind": "button", "label": "Bold"}]
    evidence = EvidenceRequest(report)

    early = start_early(judging_for(Judge({"task_done": 0.95})), evidence)

    assert early.answer_for(evidence).probability == 0.95 and early.is_finished() is is_finished
