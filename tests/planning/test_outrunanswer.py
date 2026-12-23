from __future__ import annotations

import pytest

from runtime.longtask import AutomaticTurns
from runtime.session_types import Report
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import Planner

BLIND = "I do not see the timeline."
FACT = "It costs 80 dollars."
SENT_BACK, ACCEPTED = 0.1, 0.8


class SeeingBoard(JudgedBoard):
    seeing = True


def handle(replies: list[str], transcript: str, probability_done: float = ACCEPTED,
           turns: AutomaticTurns | None = None, language: str = "en") -> Report:
    session = SeeingBoard(Planner(replies), Judge({"task_done": probability_done}), rounds=6)

    return session.handle(transcript, language, max_rounds=turns)


def test_an_answer_whose_done_was_sent_back_is_not_told_after_more_work() -> None:
    report = handle([f'answer "{BLIND}"\npress #1\ndone', "press #2\ndone", "done"],
                    "set the first clip to double speed", SENT_BACK)

    assert report.finished and report.answer == ""


@pytest.mark.parametrize("probability_done", [SENT_BACK, ACCEPTED])
@pytest.mark.parametrize(("transcript", "language"), [
    ("tell me the price and then close the tab", "en"), ("read the last email and archive it", "en"),
    ("check if the invoice arrived and archive it", "en"), ("compare the two plans and pick the best", "en"),
    ("leé el último mail y archivalo", "es"), ("leer el último mail y archivarlo", "es"),
    ("mirá si llegó la factura y archivala", "es"), ("buscá el vuelo más barato y abrilo", "es")])
def test_an_answer_given_before_the_last_step_is_told(transcript: str, language: str, probability_done: float) -> None:
    report = handle([f'answer "{FACT}"', "press #1\ndone", "press #2\ndone"], transcript, probability_done,
                    language=language)

    assert report.finished and report.answer == FACT


def test_a_long_task_with_no_closing_words_keeps_the_answer_it_gave() -> None:
    report = handle([f'press #1\nanswer "{FACT}"', "press #2\ndone", "press #3"], "read the last email and archive it",
                    turns=AutomaticTurns(6))

    assert report.finished and report.answer == FACT


@pytest.mark.parametrize(("transcript", "language"), [
    ("buscá cómo hacer pan casero", "es"), ("buscar cómo hacer pan casero", "es"),
    ("por qué no abrís las preferencias", "es"), ("qué tal si cerrás esta ventana", "es"),
    ("play who let the dogs out", "en"), ("why don't you open the settings", "en")])
@pytest.mark.parametrize("turns", [None, AutomaticTurns(6)])
def test_a_task_that_went_well_with_no_words_does_not_say_that_it_failed_to_tell(
        transcript: str, language: str, turns: AutomaticTurns | None) -> None:
    report = handle(["press #1\ndone"], transcript, turns=turns, language=language)

    assert report.finished and report.answer == ""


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


@pytest.mark.parametrize(("transcript", "language"), [("make the folders A and B", "en"), ("creá las carpetas A y B", "es")])
def test_a_long_task_on_files_is_closed_with_words_of_its_end_too(transcript: str, language: str) -> None:
    report = handle(['make_folder "~/A"\nanswer "A is there."', 'make_folder "~/B"\ndone', 'answer "A and B are there."'],
                    transcript, turns=AutomaticTurns(6), language=language)

    assert report.finished and report.answer == "A and B are there."
