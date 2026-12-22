from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.planner import BrainError
from runtime.result import FAILED, REFUSED, STOPPED, Result
from runtime.revision import Revision
from runtime.session_types import Report
from runtime.world import store
from runtime.world.course import Course
from runtime.world.schema import World

from .desk import LEARNING, NOTES, Desk, DeskSession, Planner, learned
from .test_session import world_file as world_file

OPENED = {'press button "New folder"': ('textfield "Name"', 'button "OK"')}
REQUESTS = [("en", "make a folder called Taxes in Notes"), ("es", "creá una carpeta llamada Taxes en Notas")]
UNFINISHED = LEARNING[:-1]


class FailingPlanner(Planner):
    def plan(self, *given, **named):
        if not self.replies:
            raise BrainError("the planner did not answer")
        yield from super().plan(*given, **named)


def attempted(replies: list[str], lang: str = "en", request: str = REQUESTS[0][1], desk: Desk | None = None,
              planner: Planner | None = None, defer: Callable[[Callable[[], None]], None] | None = None) -> tuple[Report, Course]:
    session = DeskSession(desk or Desk(), planner or Planner(replies))
    session.courses, session.revision = [], Revision()
    session.learn_later = defer or session.learn_later

    return session.handle(request, lang), session.courses[0]


@pytest.mark.parametrize("lang, request_said", REQUESTS)
def test_a_failed_task_leaves_what_its_controls_brought_up_and_no_request(lang: str, request_said: str, world_file: str) -> None:
    report, _ = attempted(UNFINISHED, lang, request_said)

    world = store.load()
    assert not report.finished and world.requests == ()
    assert [(skill.is_on_trial, len(skill.steps)) for skill in world.skills.values()] == [(True, 3)]
    assert {bundle: app.effects for bundle, app in world.apps.items()} == {NOTES["bundle_id"]: OPENED}
    with open(world_file, encoding="utf-8") as file:
        written = file.read().lower()
    assert not [said for said in ("taxes", "called", "carpeta") if said in written]


def test_a_task_whose_planner_failed_also_does() -> None:
    report, _ = attempted([], planner=FailingPlanner(UNFINISHED))

    assert report.error == "the planner did not answer"
    assert store.load().apps[NOTES["bundle_id"]].effects == OPENED


def test_the_planner_is_told_of_it_in_the_next_task() -> None:
    attempted(UNFINISHED)
    desk, planner = Desk(), Planner(['answer "No"\ndone'])
    desk.app = NOTES

    DeskSession(desk, planner).handle("a new folder for my trips", "en")

    assert any('press button "New folder"' in note for note in planner.requests[0][1])


def test_a_failed_task_leaves_the_skills_it_did_not_run_and_the_requests_alone() -> None:
    learned()
    before = store.load()

    attempted(UNFINISHED, request="somewhere for my taxes")

    after = store.load()
    assert (after.skills, after.requests) == (before.skills, before.requests)


def test_nothing_is_sent_to_name_what_a_failed_task_left() -> None:
    planner = Planner(UNFINISHED)

    attempted([], planner=planner)

    assert store.load().apps and {system for _, _, system in planner.requests} == {""}


class EndingDesk(Desk):
    """The desk on which pressing OK ends in this way."""

    def __init__(self, status: str) -> None:
        super().__init__()
        self.status = status

    def run(self, action, snap, lang: str, wait: bool = True) -> Result:
        done = super().run(action, snap, lang, wait)
        return Result(self.status, action.line(), "it ended") if action.target == 3 else done


@pytest.mark.parametrize("status, is_kept", [(FAILED, True), (STOPPED, False), (REFUSED, False)])
def test_a_task_the_user_stopped_or_refused_teaches_nothing(status: str, is_kept: bool) -> None:
    attempted(UNFINISHED, desk=EndingDesk(status))

    assert bool(store.load().apps) is is_kept


@pytest.mark.parametrize("lang, request_said", REQUESTS)
def test_a_stop_while_the_planner_gave_up_teaches_nothing(lang: str, request_said: str) -> None:
    desk = Desk()

    class StoppedPlanner(Planner):
        def plan(self, *given, **named):
            if not self.replies:
                desk.stop.set()
            yield from super().plan(*given, **named)

    report, _ = attempted([], lang, request_said, desk, StoppedPlanner([*UNFINISHED, ""]))

    assert desk.rows == ["Taxes"] and report.error and not report.stopped
    assert store.load() == World()


def test_a_task_marked_wrong_before_it_is_written_teaches_nothing() -> None:
    waiting: list[Callable[[], None]] = []
    _, course = attempted(UNFINISHED, defer=waiting.append)

    course.leave()
    for work in waiting:
        work()

    assert waiting and store.load() == World()


def test_with_learning_off_a_failed_task_teaches_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_WORLD", "0")

    DeskSession(Desk(), Planner(UNFINISHED)).handle(REQUESTS[0][1], "en")

    monkeypatch.setenv("FREEFALL_WORLD", "1")
    assert store.load() == World()


def test_content_that_a_failed_task_brought_up_is_not_stored(world_file: str) -> None:
    desk = Desk()
    desk.rows = ["Medical results"]

    attempted(UNFINISHED, desk=desk)

    with open(world_file, encoding="utf-8") as file:
        assert "medical" not in file.read().lower()
