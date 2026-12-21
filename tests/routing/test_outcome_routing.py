"""A request whose rules opened a page of results continues as a task when the judge wants an outcome."""
from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime.fast import READY
from runtime.judge.questions import NAME_OUTCOME
from runtime.judge.schema import Answer
from runtime.judge.settings import JudgeSettings
from runtime.judging.core import Judging
from runtime.judging.desk import Desk
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter, FakeSession, screen as screen

SEARCH = "find something for the purpose at hand"
LINE = 'open_url "https://search.example/?q=thing"'
DONE_ENTRY = LINE + "   -> done"
TABLE = {SEARCH: [(0, "search", READY, LINE, SEARCH)]}
TURNS = AutomaticTurns(16)

OPEN = "open the site and find something"
OPEN_FIRST = 'open_url "https://example.com/"'
MULTI_TABLE = {OPEN: [(0, "open", READY, OPEN_FIRST, "open the site"),
                      (1, "search", READY, LINE, "find something")]}


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


class Judge:
    name = "fake"

    def __init__(self, probability: float, backend: str = "fake") -> None:
        self.probability, self.backend, self.asked = probability, backend, []

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list[Answer]:
        question = questions[0]
        self.asked.append((question.name, evidence.text))

        return [Answer(name=question.name, probability=self.probability, backend=self.backend)]


def _judging(judge: Judge) -> Judging:
    return Judging(judge, JudgeSettings(timeout_ms=200.0), 2.5)


class JudgeCloud(FakeSession):
    """A cloud planner whose judge is the fake this test scripted."""

    def __init__(self, judge: Judge) -> None:
        super().__init__()
        self._desk = Desk(self.brain, _judging(judge))

    @property
    def judging(self) -> Desk:
        return self._desk


class RecordingCloud(JudgeCloud):
    def __init__(self, judge: Judge) -> None:
        super().__init__(judge)
        self.turns: list = []

    def handle(self, *args, **kwargs):
        self.turns.append(kwargs.get("max_rounds"))

        return super().handle(*args, **kwargs)


class PrivateReader(FakeReader):
    def front(self) -> dict:
        return {"name": "Mail", "path": "/Applications/Mail.app", "bundle_id": "com.apple.mail"}


def _live(cloud, reader=None, table=TABLE) -> tuple[LiveCommand, FakeExecutor, FakeSession, list]:
    local, executor, notes = FakeSession(), FakeExecutor(), []
    if reader is not None:
        local.reader = reader
    live = LiveCommand(local, executor, router=FakeRouter(table), log=lambda *_: None, cloud=cloud,
                       decide=notes.append)

    return live, executor, local, notes


def test_a_search_that_wants_an_outcome_continues_as_a_task(screen) -> None:
    judge = Judge(0.9)
    cloud = RecordingCloud(judge)
    live, executor, local, notes = _live(cloud)
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert executor.ran == [LINE]
    assert judge.asked == [(NAME_OUTCOME, SEARCH)]
    assert cloud.calls == [(SEARCH, [DONE_ENTRY])]
    assert cloud.turns[-1] == TURNS
    assert notes[-1]["outcome"] is True


def test_the_outcome_question_is_counted_like_the_others(screen) -> None:
    judge = Judge(0.9)
    cloud = RecordingCloud(judge)
    judging = cloud.judging.judge()
    live, executor, local, notes = _live(cloud)
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert judging is not None and judging.calls == 1 and judging.milliseconds >= 0.0


def test_a_search_that_wants_no_outcome_ends_at_the_results(screen) -> None:
    judge = Judge(0.1)
    cloud = RecordingCloud(judge)
    live, executor, local, notes = _live(cloud)
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert executor.ran == [LINE]
    assert judge.asked == [(NAME_OUTCOME, SEARCH)]
    assert cloud.calls == []
    assert notes[-1]["outcome"] is False


def test_a_local_answer_is_taken_as_no(screen) -> None:
    judge = Judge(0.99, backend="local")
    cloud = RecordingCloud(judge)
    live, executor, local, notes = _live(cloud)
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert cloud.calls == []
    assert notes[-1]["outcome"] is False


def test_without_a_cloud_planner_the_judge_is_not_asked(screen) -> None:
    judge = Judge(0.9)
    live, executor, local, notes = _live(None)
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert executor.ran == [LINE]
    assert judge.asked == []
    assert notes == []


def test_on_a_private_place_the_judge_is_not_asked(screen) -> None:
    judge = Judge(0.9)
    cloud = RecordingCloud(judge)
    live, executor, local, notes = _live(cloud, reader=PrivateReader())
    try:
        live.finish(SEARCH, "en")
    finally:
        live.close()

    assert executor.ran == [LINE]
    assert judge.asked == []
    assert cloud.calls == []


def test_a_request_whose_last_line_opens_results_continues_as_a_task(screen) -> None:
    judge = Judge(0.9)
    cloud = RecordingCloud(judge)
    live, executor, local, notes = _live(cloud, table=MULTI_TABLE)
    try:
        live.finish(OPEN, "en")
    finally:
        live.close()

    assert executor.ran == [OPEN_FIRST, LINE]
    assert judge.asked == [(NAME_OUTCOME, OPEN)]
    assert notes[-1]["outcome"] is True


def test_a_request_that_is_not_a_single_search_is_left_alone(screen) -> None:
    judge = Judge(0.9)
    cloud = RecordingCloud(judge)
    other = "open the notes app"
    table = {other: [(0, "open", READY, 'open_app "Notes"', other)]}
    live, executor, local, notes = _live(cloud, table=table)
    try:
        live.finish(other, "en")
    finally:
        live.close()

    assert not judge.asked
    assert cloud.calls == []
