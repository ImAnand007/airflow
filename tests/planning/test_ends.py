from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.asking import asks_to_be_told
from runtime.axtree import Snapshot
from runtime.closing import DEFAULT_UNFINISHED, DEFAULT_UNTOLD, closing_answer
from runtime.longtask import AutomaticTurns, Budget
from runtime.session_types import Report
from runtime.taskends import NO_ACTION, NO_ACTION_REPLY
from tests.support.closing_fakes import Closed, closing
from tests.support.longtask_fakes import BoardSession, Planner, board


def _renumbered() -> Snapshot:
    """The board with its second element read elsewhere under another handle, as a page that changed would."""
    shown = board()
    elements = list(shown.elements)
    elements[1] = replace(elements[1], frame=[300.0, 10.0, 30.0, 30.0], handle="elsewhere")

    return replace(shown, elements=elements)


class ChangingSession(BoardSession):
    """A session whose later reads renumber an element, so a planned id no longer names it."""

    def __init__(self, brain, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self.reads = 0

    def _read_front(self, heard: object) -> Snapshot:
        self.reads += 1

        return board() if self.reads == 1 else _renumbered()


@pytest.mark.parametrize("lang, transcript, expected", [
    ("en", "open notes and tell me how many there are", True),
    ("en", "open notes", False),
    ("es", "hacé tres trazos en el lienzo; decime cuántos trazos hiciste", True),
    ("es", "jugá un juego", False),
])
def test_a_request_that_asks_to_be_told_is_read_from_the_language_pack(
        lang: str, transcript: str, expected: bool) -> None:
    assert asks_to_be_told(transcript, lang) is expected


@pytest.mark.parametrize("lang, transcript, expected", [
    ("fr", "dis-moi combien il y en a", True),
    ("en", "dis-moi combien il y en a", False),
])
def test_a_request_that_asks_to_be_told_is_recognized_in_another_language(
        lang: str, transcript: str, expected: bool) -> None:
    assert asks_to_be_told(transcript, lang) is expected


def test_a_dictated_phrase_is_not_read_as_a_request_to_be_told() -> None:
    assert not asks_to_be_told('type "tell me what happened" in Notes', "en")


def test_an_empty_reply_is_retried_once_with_a_new_call_and_then_the_task_ends_with_a_reason() -> None:
    planner = Planner(["press #1", "", ""])
    session = BoardSession(planner)

    report = session.handle("press it", "en")

    assert len(planner.turns) == 3 and NO_ACTION_REPLY in planner.turns[2]["history"]
    assert not report.finished and report.error == NO_ACTION and report.answer == DEFAULT_UNFINISHED


def test_a_reply_with_only_reasoning_ends_the_task_with_a_reason() -> None:
    planner = Planner(["press #1", "I should press the button.", "I still think so."])
    session = BoardSession(planner)

    report = session.handle("press it", "en")

    assert not report.finished and report.error == NO_ACTION and report.answer == DEFAULT_UNFINISHED


def test_a_reply_whose_lines_were_all_dropped_ends_the_task_with_a_reason() -> None:
    planner = Planner(["press #1"])
    session = BoardSession(planner)

    report = session.handle("do the thing", "en", forbid=("press",))

    assert len(planner.turns) == 1 and not report.finished and not report.error
    assert report.answer == DEFAULT_UNFINISHED


def test_the_localized_reason_uses_the_language_of_the_request() -> None:
    planner = Planner(["press #1", "", ""])
    session = BoardSession(planner)

    report = session.handle("apretá el botón", "es")

    assert report.answer == "No pude terminar la tarea."


def test_a_done_after_a_line_that_went_stale_is_not_accepted() -> None:
    planner = Planner(["press #1\npress #2\ndone", "done"])
    session = ChangingSession(planner)

    report = session.handle("press the thing", "en")

    assert len(planner.turns) == 2 and not report.finished
    assert [action["status"] for action in report.actions] == ["done", "stale"]


def test_a_finished_request_that_asked_to_be_told_is_closed_with_the_planners_answer() -> None:
    planner = Planner(["press #1\ndone", 'answer "I pressed one control."'])
    session = BoardSession(planner)

    report = session.handle("press it and tell me what happened", "en", max_rounds=AutomaticTurns(3))

    assert report.finished and report.answer == "I pressed one control."
    assert len(planner.turns) == 2


def test_a_finished_request_that_asked_to_be_told_falls_back_to_the_localized_reason() -> None:
    planner = Planner(["press #1\ndone", "done"])
    session = BoardSession(planner)

    report = session.handle("press it and tell me what happened", "en", max_rounds=AutomaticTurns(3))

    assert report.finished and report.answer == DEFAULT_UNTOLD


def test_a_finished_request_that_did_not_ask_to_be_told_is_not_closed_again() -> None:
    planner = Planner(["press #1\ndone"])
    session = BoardSession(planner)

    report = session.handle("press it", "en", max_rounds=AutomaticTurns(3))

    assert report.finished and not report.answer and len(planner.turns) == 1


def test_a_finished_report_that_asked_to_be_told_is_closed_with_one_planner_answer() -> None:
    brain = Closed(reply='answer "I pressed one control."')
    report = Report(lang="en", transcript="press it and tell me what happened", finished=True)

    closing_answer(closing(brain, report))

    assert report.answer == "I pressed one control." and len(brain.turns) == 1


def test_a_finished_report_that_asked_to_be_told_falls_back_to_the_localized_reason() -> None:
    brain = Closed(reply="done")
    report = Report(lang="en", transcript="press it and tell me what happened", finished=True)

    closing_answer(closing(brain, report))

    assert report.answer == DEFAULT_UNTOLD and len(brain.turns) == 1


def test_a_finished_report_that_did_not_ask_to_be_told_is_left_alone() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="press it", finished=True)

    closing_answer(closing(brain, report))

    assert brain.turns == [] and report.answer == ""


def test_a_report_that_ended_without_a_done_is_closed_with_the_planners_words() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="press it")

    closing_answer(closing(brain, report))

    assert report.answer == "closed." and len(brain.turns) == 1


def test_a_short_report_that_ended_without_a_done_gets_the_localized_reason() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="press it")

    closing_answer(closing(brain, report, budget=Budget(4, 4, long=False)))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED
