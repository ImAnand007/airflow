from __future__ import annotations

import pytest

from runtime.closing import DEFAULT_UNTOLD
from runtime.longtask import AutomaticTurns
from runtime.session_types import Report
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import Planner

BLIND = "I do not see the timeline."
SENT_BACK, ACCEPTED = 0.1, 0.8


class SeeingBoard(JudgedBoard):
    seeing = True


def handle(replies: list[str], transcript: str, probability_done: float = ACCEPTED,
           turns: AutomaticTurns | None = None) -> Report:
    session = SeeingBoard(Planner(replies), Judge({"task_done": probability_done}), rounds=6)

    return session.handle(transcript, "en", max_rounds=turns)


@pytest.mark.parametrize("probability_done", [SENT_BACK, ACCEPTED])
def test_an_answer_from_before_the_work_is_not_told_once_the_work_is_done(probability_done: float) -> None:
    replies = [f'answer "{BLIND}"\npress #1', "press #2\ndone", "done"]

    report = handle(replies, "set the first clip to double speed", probability_done)

    assert report.finished and report.answer == ""


def test_an_answer_whose_done_was_sent_back_is_not_told_after_more_work() -> None:
    report = handle([f'answer "{BLIND}"\npress #1\ndone', "press #2\ndone", "done"],
                    "set the first clip to double speed", SENT_BACK)

    assert report.finished and report.answer == ""


def test_an_answer_asked_for_before_another_step_is_kept() -> None:
    report = handle(['answer "It costs 80 dollars."', "press #1\ndone"], "tell me the price and then close the tab")

    assert report.finished and report.answer == "It costs 80 dollars."


def test_an_answer_told_again_after_the_work_is_kept() -> None:
    report = handle([f'answer "{BLIND}"\npress #1', 'press #2\nanswer "It is at double speed."\ndone', "done"],
                    "set the first clip to double speed")

    assert report.finished and report.answer == "It is at double speed."


def test_the_words_said_ahead_of_the_step_they_announce_are_kept() -> None:
    report = handle(['answer "The cheapest is the blue one, I add it."\npress #1\ndone', "done"], "add the cheapest one")

    assert report.finished and report.answer == "The cheapest is the blue one, I add it."


def test_a_long_task_is_closed_with_words_of_its_end_and_not_of_one_of_its_parts() -> None:
    report = handle(['press #1\nanswer "Booked table A."', "press #2\ndone", 'answer "Booked tables A and B."'],
                    "book tables A and B", turns=AutomaticTurns(6))

    assert report.finished and report.answer == "Booked tables A and B."


def test_a_long_task_with_no_closing_words_does_not_say_that_it_failed_to_tell() -> None:
    report = handle(['press #1\nanswer "Booked table A."', "press #2\ndone", "press #3"], "book tables A and B",
                    turns=AutomaticTurns(6))

    assert report.finished and report.answer == "" != DEFAULT_UNTOLD
