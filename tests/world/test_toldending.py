from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.judge.schema import Answer
from runtime.judging.desk import Desk as JudgingDesk
from runtime.longtask import AutomaticTurns
from tests.planning.test_judging_completion import Judge, judging_for

from .desk import LEARNING, NAMING, Desk, DeskSession, Planner, ask

DONE_WORDS = 'answer "Done: the Taxes folder is in Notes."'
LAST_REPLY = "wait"
LAST_STEP = "press #3 -> done"


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("AIRFLOW_WORLD", "1")
    monkeypatch.setenv("AIRFLOW_WORLD_FILE", str(tmp_path / "world.yaml"))


class JudgeOfTheLastStep(Judge):
    """Says that the task is finished once its last step ran."""

    def __init__(self) -> None:
        super().__init__({})
        self.has_seen_the_end = threading.Event()

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        is_done = LAST_STEP in evidence.text
        if is_done:
            self.has_seen_the_end.set()

        return [Answer(name=questions[0].name, probability=0.95 if is_done else 0.05, backend="fake")]


class WaitingPlanner(Planner):
    def __init__(self, replies: list[str], judge: JudgeOfTheLastStep) -> None:
        super().__init__(replies)
        self.judge = judge

    def plan(self, *arguments, **options) -> Iterator[Action]:
        if len(self.replies) == len((LAST_REPLY, NAMING)):
            self.judge.has_seen_the_end.wait(2.0)

        yield from super().plan(*arguments, **options)


def made_with_an_early_end(replies: list[str], request: str) -> None:
    judge, desk = JudgeOfTheLastStep(), Desk()
    planner = WaitingPlanner([*replies, NAMING], judge)
    session = DeskSession(desk, planner)
    session._judging = JudgingDesk(planner, judging_for(judge))

    report = session.handle(request, "en")

    assert report.finished and report.early_done and report.answer and desk.rows == ["Taxes"]


def test_a_task_that_ended_early_on_words_of_what_was_done_is_done_again_without_the_planner() -> None:
    made_with_an_early_end([*LEARNING[:3], DONE_WORDS], "make a folder called Taxes in Notes")

    again, desk, planner = ask("Make a folder called Trips in Notes.", [])

    assert again.finished and desk.rows == ["Trips"]
    assert planner.requests == []


@pytest.mark.parametrize(("replies", "request_words"), [
    ([*LEARNING[:3], DONE_WORDS], "tell me the folders of Notes and make one called {name} in Notes"),
    ([*LEARNING[:2], DONE_WORDS, LEARNING[2], LAST_REPLY], "make a folder called {name} in Notes")])
def test_a_task_that_told_something_on_the_way_or_was_asked_to_still_asks_the_planner(
        replies: list[str], request_words: str) -> None:
    made_with_an_early_end(replies, request_words.format(name="Taxes"))

    _, _, planner = ask(request_words.format(name="Trips"), [])

    assert planner.requests


def test_words_told_before_a_later_program_ran_are_not_the_end_of_a_long_task() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    replies = ['run "create folder" "Trips"\nanswer "Trips is there."\nlook', 'run "create folder" "Work"\ndone',
               'answer "Trips and Work are there."']
    desk = Desk()

    report = DeskSession(desk, Planner(replies)).handle("folders for trips and work", "en", max_rounds=AutomaticTurns(6))

    assert report.finished and desk.rows == ["Trips", "Work"]
    assert report.answer == "Trips and Work are there."
