from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from runtime.judge.schema import Answer
from runtime.judging.completion import NOT_DONE
from runtime.judging.restated import says_again
from runtime.longtask import AutomaticTurns
from runtime.repeatedanswer import AnswersSinceTheLastAction
from runtime.session_types import Report
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.planning.test_longtask import Planner


def test_a_judge_that_is_sure_the_task_is_not_done_sends_the_done_back_once() -> None:
    planner = Planner(["done", "done"])
    judge = Judge({"task_done": 0.1})
    session = JudgedBoard(planner, judge, rounds=4)

    report = session.handle("play a game", "en")

    assert report.finished
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert report.judge_objections == 1 and report.judge_overruled == 1
    assert any(NOT_DONE in line for line in planner.turns[1]["history"])


def test_a_judge_that_is_not_confident_never_objects() -> None:
    planner = Planner(["done"])
    judge = Judge({"task_done": 0.5})
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert report.finished and len(planner.turns) == 1
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert report.judge_objections == 0 and report.judge_overruled == 0


def test_a_new_action_between_two_dones_allows_a_second_objection() -> None:
    planner = Planner(["done", "press #1\ndone", "done"])
    judge = Judge({"task_done": 0.1})
    session = JudgedBoard(planner, judge, rounds=5)

    report = session.handle("play a game", "en")

    assert report.finished and session.ex.ran == ["press #1"]
    assert report.judge_objections == 2 and report.judge_overruled == 1


class ExplainingJudge(Judge):
    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        """Answer as scripted and name the part that is not done."""
        answers = super().decide(questions, evidence, timeout_in_seconds)

        return [replace(answer, missing='the "Total" column') for answer in answers]


def test_a_done_that_is_sent_back_says_which_part_the_judge_did_not_see() -> None:
    planner = Planner(["done", "press #1\ndone", "done"])
    session = JudgedBoard(planner, ExplainingJudge({"task_done": 0.1}), rounds=4)

    report = session.handle("add a total column", "en")

    objection = next(line for line in planner.turns[1]["history"] if line.startswith(NOT_DONE))
    assert 'the \\"Total\\" column' in objection
    assert report.finished and session.ex.ran == ["press #1"]


def test_a_sent_back_answer_is_known_whether_or_not_the_judge_said_what_is_missing() -> None:
    answers = AnswersSinceTheLastAction()

    answers.read_round(['answer "Done."', f'{NOT_DONE} What it did not see done: "the total".'], ran_an_action=False)

    assert answers.is_sent_back


CLOSED = 'press #2\nanswer "The office closed at 16:00, so I cannot book the room."\ndone'
STILL_CLOSED = 'press #1\nanswer "The office closed at 16:00, so I could not book the room."\ndone'


def _handle(replies: list[str], request: str, language: str = "en") -> tuple[Planner, Report]:
    planner = Planner(replies)
    session = JudgedBoard(planner, Judge({"task_done": 0.1}))
    session.ex.confirmer, session.ex.review = "direct", SimpleNamespace(allows=lambda action, snapshot: True)

    return planner, session.handle(request, language, max_rounds=AutomaticTurns(12))


def test_a_done_that_tells_again_what_was_sent_back_twice_stands() -> None:
    planner, report = _handle([CLOSED, *[STILL_CLOSED] * 9], "book the room")

    assert report.finished and report.judge_objections == 2 and report.judge_overruled == 1
    assert len(planner.turns) == 4
    assert report.answer == "The office closed at 16:00, so I could not book the room."


@pytest.mark.parametrize(("language", "sent"), [("en", "Sent the report to"), ("es", "Le mandé el informe a")])
def test_the_done_of_each_part_of_a_task_is_checked(language: str, sent: str) -> None:
    parts = [reply for name in ("Ana", "Luis") for reply in (f'press #1\nanswer "{sent} {name}."', "done")]

    _, report = _handle([*parts, "done"], "send the report to Ana, Luis and Marta", language)

    assert report.judge_objections == 2


def test_the_words_of_a_short_task_do_not_pass_for_an_outcome_told_again() -> None:
    planner = Planner(['press #1\nanswer "Moved the file."', "done", "press #2", "done", "press #1", "done", "done"])
    session = JudgedBoard(planner, Judge({"task_done": 0.1}), rounds=8)

    report = session.handle("move the file and close it", "en")

    assert report.judge_objections == 3


def test_an_answer_with_another_figure_or_outcome_is_checked_on_its_own() -> None:
    assert says_again("Moved 3 of the 10 files.", ["Moved 3 of the 10 files"] * 2)
    assert not says_again("Moved 4 of the 10 files.", ["Moved 3 of the 10 files."] * 2)
    assert not says_again("Everything is booked.", ["The office is closed."] * 2)
    assert not says_again("", ["", ""])
