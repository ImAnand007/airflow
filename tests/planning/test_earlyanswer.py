from __future__ import annotations

import pytest

from runtime.judging.early import start_early
from runtime.judging.evidence import EvidenceRequest
from runtime.session_types import Report
from tests.planning.test_judging_completion import JudgedBoard, judging_for
from tests.planning.test_judging_early import AnsweredJudge, GatedPlanner
from tests.support.longtask_fakes import Planner

TOLD = "The population is 45,892,285."


class SeeingBoard(JudgedBoard):
    seeing = True


def handle(replies: list[str], transcript: str, language: str = "en") -> tuple[Report, SeeingBoard]:
    judge = AnsweredJudge({"task_done": 0.95})
    planner = GatedPlanner(replies)
    planner.gate = judge.answered
    session = SeeingBoard(planner, judge, rounds=5)

    return session.handle(transcript, language), session


@pytest.mark.parametrize(("transcript", "language"), [
    ("what is the population on this page", "en"), ("cuál es la población según esta página", "es"),
    ("search for the population", "en"), ("buscá la población", "es"), ("buscar la población", "es")])
def test_the_answer_in_hand_is_told_when_the_judge_ends_the_task(transcript: str, language: str) -> None:
    report, session = handle(["press #1", f'answer "{TOLD}"'], transcript, language)

    assert report.finished and report.early_done
    assert report.answer == TOLD
    assert len(session.brain.turns) == 2


@pytest.mark.parametrize(("transcript", "language"), [
    ("open the page and tell me the population", "en"), ("abrí la página y decime la población", "es"),
    ("cómo llego al centro", "es"), ("how do I get to the center", "en")])
def test_a_request_to_be_told_something_goes_on_until_it_is_told(transcript: str, language: str) -> None:
    report, session = handle(["press #1", "press #2", f'answer "{TOLD}"\ndone'], transcript, language)

    assert session.ex.ran == ["press #1", "press #2"]
    assert report.finished and report.answer == TOLD


@pytest.mark.parametrize(("transcript", "language"), [
    ("buscá cómo hacer pan casero", "es"), ("buscar cómo hacer pan casero", "es"),
    ("search how long to boil an egg", "en"), ("play who let the dogs out", "en")])
def test_a_question_that_is_what_to_search_or_play_does_not_hold_the_end(transcript: str, language: str) -> None:
    report, session = handle(["press #1", "press #2", "done"], transcript, language)

    assert report.early_done and session.ex.ran == ["press #1"]


@pytest.mark.parametrize(("transcript", "language"), [
    ("a qué hora cierra", "es"), ("che, cuánto falta", "es"), ("hey what's the time", "en"),
    ("check what time it is", "en")])
def test_a_question_after_another_word_still_waits_for_its_answer(transcript: str, language: str) -> None:
    report, session = handle(["press #1", "press #2", f'answer "{TOLD}"\ndone'], transcript, language)

    assert report.answer == TOLD and session.ex.ran == ["press #1", "press #2"]


def test_a_request_that_was_told_already_ends_early() -> None:
    report, session = handle([f'press #1\nanswer "{TOLD}"', "press #2"], "open the page and tell me the population")

    assert report.early_done and report.answer == TOLD
    assert session.ex.ran == ["press #1"]


def test_an_answer_told_before_the_judge_is_back_waits_for_it_instead_of_asking_the_planner_again() -> None:
    judge = AnsweredJudge({"task_done": 0.95})
    judge.delay_in_seconds = 0.1
    session = SeeingBoard(Planner(["press #1", f'answer "{TOLD}"', "press #2"]), judge, rounds=5)

    report = session.handle("search for the population", "en")

    assert report.early_done and report.answer == TOLD
    assert session.ex.ran == ["press #1"] and len(session.brain.turns) == 2


def test_a_task_that_did_more_than_the_judge_saw_does_not_end_on_its_answer() -> None:
    report = Report(lang="en", transcript="search for the population", answer=TOLD)
    evidence = EvidenceRequest(report)
    early = start_early(judging_for(AnsweredJudge({"task_done": 0.95})), evidence)
    early.answer_for(evidence)

    report.actions.append({"line": "press #1", "status": "done", "kind": "button", "label": "Find"})

    assert not early.ends_with_the_answer() and not report.finished
