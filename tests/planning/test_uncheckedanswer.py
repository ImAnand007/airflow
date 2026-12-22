from __future__ import annotations

import pytest

from runtime.closing import DEFAULT_UNFINISHED
from runtime.longtask import AutomaticTurns
from runtime.session_types import Report
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import BoardSession, Planner

CLAIMED = 'press #1\nanswer "I sent it."\ndone'
TURNS = AutomaticTurns(6)


class ReadingBoard(JudgedBoard):
    def _read(self, is_cloud: bool) -> tuple[str, list[str]]:
        return "Page text: draft", ["draft"]


def handle(replies: list[str], *, is_advancing: bool, turns: AutomaticTurns | None = TURNS) -> Report:
    session = BoardSession(Planner(replies), rounds=6)
    session.advancing = is_advancing

    return session.handle("send it", "en", max_rounds=turns)


@pytest.mark.parametrize("later", [["done"], ["press #1"] * 2])
def test_a_success_told_before_its_effect_was_seen_is_not_said_when_the_task_fails(later: list[str]) -> None:
    report = handle([CLAIMED, *later, 'answer "It was not sent."'], is_advancing=False)

    assert report.error and not report.finished
    assert report.answer == "It was not sent."


def test_a_short_request_that_fails_says_so_instead_of_the_success_it_told_ahead() -> None:
    report = handle([CLAIMED, "done"], is_advancing=False, turns=None)

    assert report.error and report.answer == DEFAULT_UNFINISHED


def test_an_answer_told_ahead_is_kept_once_the_planner_sees_the_effect_and_is_done() -> None:
    report = handle([CLAIMED, "done"], is_advancing=True)

    assert report.finished and report.answer == "I sent it."


def test_an_answer_given_again_on_the_new_screen_is_kept() -> None:
    report = handle([CLAIMED, *['answer "It is still a draft."'] * 3], is_advancing=True)

    assert not report.finished and report.answer == "It is still a draft."


def test_an_answer_whose_done_was_sent_back_is_not_said_when_the_task_then_fails() -> None:
    planner = Planner(["read", 'answer "I sent it."\ndone', *["press #1"] * 4])
    session = ReadingBoard(planner, Judge({"task_done": 0.1}), rounds=6)
    session.advancing = False

    report = session.handle("send it", "en")

    assert report.error and report.answer == DEFAULT_UNFINISHED
