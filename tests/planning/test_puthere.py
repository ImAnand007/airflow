"""A request to put a result in a place is not finished by an answer given somewhere else."""
from __future__ import annotations

import pytest

from runtime import preferences, puthere
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.replanwait import RoundState
from runtime.result import DONE, Result
from runtime.session_types import Report
from runtime.taskends import Ending, TaskEnds
from tests.support.longtask_fakes import BoardSession, Hands, Planner

PUT_HERE = "find out what year Ada Lovelace was born and write it here"
NOTES = Snapshot(app={"name": "Notes"}, window="Shopping list")
CHROME = Snapshot(app={"name": "Chrome"}, window="Search")


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


class WritingHands(Hands):
    """An executor that records the app each action ran in."""

    def __init__(self, app: str) -> None:
        super().__init__()
        self.app = app

    def run(self, action: Action, snapshot: Snapshot, language: str, wait: bool = True) -> Result:
        self.ran.append(action.line())

        return Result(DONE, action.line(), app=self.app)


class WritingSession(BoardSession):
    def __init__(self, brain: Planner, app: str, rounds: int = 6) -> None:
        super().__init__(brain, rounds)
        self.ex = WritingHands(app)


def put_report() -> Report:
    report = Report(lang="en", transcript=PUT_HERE)
    report.finished = True
    report.answer = "1815"

    return report


def ending(report: Report, history: list[str]) -> Ending:
    return Ending(report, history, RoundState(), True, True, False)


def test_a_put_request_that_answered_without_writing_gets_one_corrective_round() -> None:
    report = put_report()
    history: list[str] = []

    assert TaskEnds().round_ended(ending(report, history))

    assert not report.finished
    assert history == [puthere.CORRECTIVE]


def test_the_corrective_telling_is_only_given_once() -> None:
    report = put_report()
    history: list[str] = []
    ends = TaskEnds()

    ends.round_ended(ending(report, history))
    ends.round_ended(ending(report, history))

    assert history.count(puthere.CORRECTIVE) == 1


def test_a_request_that_only_asks_a_question_is_not_corrected() -> None:
    report = Report(lang="en", transcript="what year was Ada Lovelace born")
    report.finished = True
    report.answer = "1815"
    history: list[str] = []

    assert not TaskEnds().round_ended(ending(report, history))

    assert history == []


def test_a_put_request_that_wrote_somewhere_is_not_corrected() -> None:
    report = put_report()
    report.actions.append({"line": 'type #1 "1815"', "verb": "type", "status": DONE, "app": "Notes"})
    history: list[str] = []

    assert not TaskEnds().round_ended(ending(report, history))

    assert history == []


def test_a_write_in_another_app_still_counts_as_having_written() -> None:
    report = put_report()
    report.actions.append({"line": 'type #1 "1815"', "verb": "type", "status": DONE, "app": "Chrome"})
    history: list[str] = []

    assert not TaskEnds().round_ended(ending(report, history))

    assert history == []


def test_a_failed_write_is_not_a_write() -> None:
    report = put_report()
    report.actions.append({"line": 'type #1 "1815"', "verb": "type", "status": "failed", "app": "Notes"})
    history: list[str] = []

    assert TaskEnds().round_ended(ending(report, history))


@pytest.mark.parametrize("action", [
    {"line": "key cmd+v", "verb": "key"},
    {"line": "key command+v", "verb": "key"},
    {"line": "press #4", "verb": "press", "label": "Edit > Paste"},
    {"line": "press #4", "verb": "press", "label": "Pegar"},
])
def test_a_paste_by_its_shortcut_or_its_menu_item_counts_as_having_written(action: dict[str, str]) -> None:
    report = put_report()
    report.actions.append({**action, "status": DONE})
    history: list[str] = []

    assert not TaskEnds().round_ended(ending(report, history))
    assert history == []


@pytest.mark.parametrize("action", [
    {"line": "key cmd+c", "verb": "key"},
    {"line": "press #4", "verb": "press", "label": "Copy"},
])
def test_a_shortcut_or_a_control_that_does_not_paste_is_not_a_write(action: dict[str, str]) -> None:
    report = put_report()
    report.actions.append({**action, "status": DONE})

    assert TaskEnds().round_ended(ending(report, []))


def test_the_corrective_line_never_names_the_app_the_request_started_in() -> None:
    assert "Notes" not in puthere.CORRECTIVE


def test_a_put_request_that_declared_done_without_writing_gets_the_corrective_round() -> None:
    report = Report(lang="en", transcript=PUT_HERE)
    report.finished = True
    history: list[str] = []

    assert TaskEnds().round_ended(ending(report, history))

    assert puthere.CORRECTIVE in history


def test_a_stopped_request_is_not_given_the_corrective_round() -> None:
    report = put_report()
    report.stopped = True
    history: list[str] = []

    assert not TaskEnds().round_ended(ending(report, history))

    assert history == []


def test_a_local_planner_is_never_given_the_corrective_round() -> None:
    report = put_report()
    history: list[str] = []
    end = Ending(report, history, RoundState(), False, True, False)

    assert not TaskEnds().round_ended(end)
    assert history == []


def test_the_corrective_round_reaches_the_cloud_planner_once() -> None:
    planner = Planner(['answer "1815"\ndone', 'answer "1815"\ndone'])
    session = BoardSession(planner, rounds=6)

    report = session.handle(PUT_HERE, "en")

    told = [line for turn in planner.turns for line in turn["history"] if line == puthere.CORRECTIVE]
    assert len(told) == 1
    assert report.answer == "1815"


def test_a_put_request_that_typed_elsewhere_finishes_without_a_corrective_round() -> None:
    planner = Planner(['type #1 "1815"\ndone'])
    session = WritingSession(planner, "Chrome")

    report = session.handle(PUT_HERE, "en")

    told = [line for turn in planner.turns for line in turn["history"] if line == puthere.CORRECTIVE]
    assert told == []
    assert report.finished
