from __future__ import annotations

import pytest

from runtime.executor import FAILED, Result
from runtime.longtask import AutomaticTurns
from runtime.taskends import IDLE, idle_rounds_limit
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import BoardSession, Hands, Planner

ANSWER = 'answer "Two hundred"'
IDLE_ERROR = IDLE.format(n=idle_rounds_limit())


class Clumsy(Hands):
    """Hands that cannot carry out one line."""

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(FAILED if action.line() == "press #2" else super().run(action, snap, lang).status, action.line())


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "what's the total"),
    ("en", "How many rows are there?"),
    ("en", "open the report and tell me the total"),
    ("es", "abrí el informe y decime el total"),
    ("es", "¿Cuántas filas hay?"),
    ("es", "Che, ¿a qué hora es la reunión?"),
])
def test_an_answer_repeated_without_done_ends_the_task_well(language: str, request_text: str) -> None:
    session = BoardSession(Planner(["press #1", *[ANSWER] * 6]), rounds=12)

    report = session.handle(request_text, language, max_rounds=AutomaticTurns(12))

    assert report.finished and not report.error
    assert report.answer == "Two hundred"


@pytest.mark.parametrize("request_text", [
    "press the button",
    "open the report and send it to Ana",
    "tell me the total and send it to Ana",
    "what is the total and then close the window",
    "what is the total, close the window",
    "when you see the total close the window",
    "write the total in the note",
])
def test_a_request_to_do_something_is_not_done_by_repeating_an_answer(request_text: str) -> None:
    session = BoardSession(Planner(["press #1", *[ANSWER] * 8]), rounds=12)

    report = session.handle(request_text, "en", max_rounds=AutomaticTurns(12))

    assert report.error == IDLE_ERROR and not report.finished


def test_a_failed_action_is_not_a_success_however_often_the_answer_is_repeated() -> None:
    session = BoardSession(Planner(["press #2", "press #1", *[ANSWER] * 6]), rounds=12)
    session.ex = Clumsy()

    report = session.handle("tell me the total", "en", max_rounds=AutomaticTurns(12))

    assert "press #2" in session.ex.ran
    assert report.error == IDLE_ERROR and not report.finished


def test_answers_that_differ_do_not_end_the_task_well() -> None:
    session = BoardSession(Planner([f'answer "{count}"' for count in range(8)]), rounds=12)

    report = session.handle("tell me the total", "en", max_rounds=AutomaticTurns(12))

    assert report.error == IDLE_ERROR and not report.finished


def test_a_judge_that_does_not_see_the_request_done_keeps_the_error_and_the_answer() -> None:
    session = JudgedBoard(Planner(["press #1", *[ANSWER] * 8]), Judge({"task_done": 0.1}), rounds=12)

    report = session.handle("tell me the total", "en", max_rounds=AutomaticTurns(12))

    assert report.error == IDLE_ERROR and not report.finished
    assert report.answer == "Two hundred"
