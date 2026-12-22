from __future__ import annotations

import pytest

from runtime.executor import FAILED, Result
from runtime.longtask import AutomaticTurns
from runtime.taskends import IDLE, idle_rounds_limit
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import BoardSession, Hands, Planner

ANSWER = 'answer "Two hundred"'
OTHER_ANSWER = 'answer "Three hundred"'
IDLE_ERROR = IDLE.format(n=idle_rounds_limit())


class Clumsy(Hands):
    """Hands that cannot carry out one line."""

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(FAILED if action.line() == "press #2" else super().run(action, snap, lang).status, action.line())


class LateJudge(Judge):
    """A judge that sees the request done only after the last scripted reply."""

    def __init__(self, planner: Planner) -> None:
        super().__init__({})
        self.planner = planner

    def decide(self, questions, evidence, timeout_in_seconds):
        self.probabilities = {"task_done": 0.1 if self.planner.replies else 0.9}
        return super().decide(questions, evidence, timeout_in_seconds)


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


def test_an_answer_given_twice_is_not_asked_for_a_third_time() -> None:
    planner = Planner([ANSWER] * 6)

    report = BoardSession(planner, rounds=12).handle("what's the total", "en", max_rounds=AutomaticTurns(12))

    assert report.finished and not report.error
    assert len(planner.turns) == 2


def test_an_answer_given_again_after_the_judge_sent_it_back_ends_the_task_well() -> None:
    session = JudgedBoard(Planner(["press #1", *[ANSWER] * 8]), Judge({"task_done": 0.1}), rounds=12)

    report = session.handle("tell me the total", "en", max_rounds=AutomaticTurns(12))

    assert report.finished and not report.error
    assert report.answer == "Two hundred"
    assert report.judge_objections == 1 and report.judge_overruled == 1


@pytest.mark.parametrize("replies", [
    [f"press #1\n{ANSWER}", ANSWER, "look"],
    [f"press #1\n{ANSWER}", ANSWER, "read"],
    [f"press #1\n{ANSWER}", ANSWER, f"{ANSWER}\nlook"],
    [ANSWER, "press #1", ANSWER, "look"],
])
def test_an_answer_the_judge_sent_back_gives_way_to_what_a_new_look_tells(replies: list[str]) -> None:
    planner = Planner([*replies, f"{OTHER_ANSWER}\ndone"])
    session = JudgedBoard(planner, LateJudge(planner), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=AutomaticTurns(12))

    assert report.finished and report.answer == "Three hundred"


@pytest.mark.parametrize("last_replies", [["look"] * 6, ["read"] * 6, [""], [OTHER_ANSWER]])
@pytest.mark.parametrize("first_replies", [[ANSWER, ANSWER], [ANSWER, f"{ANSWER}\ndone"]])
@pytest.mark.parametrize("turns", [12, AutomaticTurns(12)])
def test_an_answer_the_judge_sent_back_is_no_success_until_it_is_given_again(
        first_replies: list[str], last_replies: list[str], turns: int | AutomaticTurns) -> None:
    session = JudgedBoard(Planner([*first_replies, *last_replies]), Judge({"task_done": 0.1}), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=turns)

    assert report.error == IDLE_ERROR and not report.finished


def test_an_answer_repeated_with_a_done_the_judge_sent_back_is_judged_once_in_that_reply() -> None:
    planner = Planner([ANSWER, f"{ANSWER}\ndone", f"{OTHER_ANSWER}\ndone"])
    session = JudgedBoard(planner, Judge({"task_done": 0.1}), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=12)

    assert report.finished and report.answer == "Three hundred"


@pytest.mark.parametrize("replies", [
    ["look", ANSWER, f"{ANSWER}\ndone"], [ANSWER, f"{ANSWER}\nlook", "done"], [ANSWER, "done", f"{ANSWER}\nlook"]])
def test_an_answer_given_twice_stands_in_the_last_round_when_the_planner_holds_to_it(replies: list[str]) -> None:
    session = JudgedBoard(Planner(replies), Judge({"task_done": 0.1}), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=12)

    assert report.finished and report.answer == "Two hundred"


@pytest.mark.parametrize("last_reply", [f"{ANSWER}\nlook", f"{ANSWER}\nread"])
def test_an_answer_repeated_to_look_once_more_waits_for_that_look(last_reply: str) -> None:
    session = BoardSession(Planner(["press #1", ANSWER, last_reply, f"{OTHER_ANSWER}\ndone"]), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=AutomaticTurns(12))

    assert report.answer == "Three hundred"


def test_an_answer_from_before_an_action_is_not_repeated_by_the_one_that_follows_it() -> None:
    session = BoardSession(Planner([ANSWER, "press #1", ANSWER, f"{OTHER_ANSWER}\ndone"]), rounds=12)

    report = session.handle("what's the total", "en", max_rounds=AutomaticTurns(12))

    assert report.finished and report.answer == "Three hundred"


def test_a_repeated_answer_the_check_refuses_does_not_end_the_task_before_the_planner_goes_on() -> None:
    session = BoardSession(Planner(["press #1", ANSWER, ANSWER, "press #2", f"{ANSWER}\ndone"]), rounds=12)
    session.advancing = False

    session.handle("what's the total", "en", max_rounds=AutomaticTurns(12))

    assert session.ex.ran == ["press #1", "press #2"]


def test_a_format_that_missed_its_text_is_no_success_by_looking_after_a_repeated_answer() -> None:
    session = BoardSession(Planner(["key cmd+b", ANSWER, ANSWER, "look", "look"]), rounds=12)

    report = session.handle("make the title bold and tell me the total", "en", max_rounds=AutomaticTurns(12))

    assert report.error == IDLE_ERROR and not report.finished
