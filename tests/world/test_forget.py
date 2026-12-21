from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

from runtime.actions import Action, parse_line
from runtime.snapshot import Snapshot
from runtime.world import store
from runtime.world.course import Course
from runtime.world.schema import App, Skill, World
from tests.world.desk import NOTES
from tests.world.test_session import LEARNING, NAMING, Desk, DeskSession, Planner, ask, learned
from tests.world.test_session import world_file as world_file

FOLDER = "create folder"
APPS = {NOTES["bundle_id"]: App(NOTES["bundle_id"], NOTES["name"])}


def told(request: str, replies: list[str], defer: Callable[[Callable[[], None]], None] | None = None,
         desk: Desk | None = None) -> list[Course]:
    desk = desk or Desk()
    session = DeskSession(desk, Planner(replies))
    session.courses = []
    if defer is not None:
        session.learn_later = defer
    session.handle(request, "en")

    return session.courses


def record() -> tuple[int, int]:
    skill = store.load().skills[FOLDER]

    return skill.wins, skill.losses


def test_a_wrong_task_leaves_neither_its_skill_nor_its_request() -> None:
    (course,) = told("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    assert FOLDER in store.load().skills and store.load().requests

    course.forget()

    assert store.load().skills == {} and store.load().requests == ()


def test_a_correction_that_comes_before_the_learning_wins() -> None:
    pending: list[Callable[[], None]] = []
    (course,) = told("make a folder called Taxes in Notes", [*LEARNING, NAMING], pending.append)

    course.forget()
    pending.pop()()

    assert store.load().skills == {} and store.load().requests == ()


def test_a_task_that_was_left_teaches_nothing_once_its_learning_is_due() -> None:
    pending: list[Callable[[], None]] = []
    (course,) = told("make a folder called Taxes in Notes", [*LEARNING, NAMING], pending.append)

    course.leave()
    store.clear()
    pending.pop()()

    assert store.load() == World()


class CorrectedWhileNaming(Planner):
    def __init__(self, courses: list[Course]) -> None:
        super().__init__([*LEARNING, NAMING])
        self.courses = courses

    def plan(self, lang, transcript, snap, history, notes=None, system=None) -> Iterator[Action]:
        if self.replies == [NAMING]:
            self.courses[0].forget()
        yield from super().plan(lang, transcript, snap, history, notes, system)


def test_a_correction_that_comes_while_the_skill_is_being_named_wins() -> None:
    courses: list[Course] = []
    pending: list[Callable[[], None]] = []
    planner = CorrectedWhileNaming(courses)
    session = DeskSession(Desk(), planner)
    session.courses, session.learn_later = courses, pending.append
    session.handle("make a folder called Taxes in Notes", "en")

    pending.pop()()

    assert planner.replies == [] and store.load().skills == {} and store.load().requests == ()


def test_a_request_that_ran_for_the_task_goes_and_its_older_skill_has_failed() -> None:
    learned()
    (course,) = told("make a folder called Trips in Notes", [])
    assert record() == (2, 0)

    course.forget()

    assert record() == (1, 1) and store.load().requests == ()


def test_a_replay_told_wrong_before_it_is_scored_ends_the_same() -> None:
    learned()
    pending: list[Callable[[], None]] = []
    (course,) = told("make a folder called Trips in Notes", [], pending.append)

    course.forget()
    pending.pop()()

    assert record() == (1, 1) and store.load().requests == ()


def test_the_words_a_planner_answered_with_an_older_skill_go_and_other_requests_stay() -> None:
    learned()
    (kept,) = store.load().requests
    (course,) = told("a Notes folder for Trips", ['run "create folder" "Trips"\ndone'])
    assert len(store.load().requests) == 2

    course.forget()

    assert store.load().requests == (kept,) and record() == (1, 1)


def test_the_same_words_that_another_skill_carries_out_stay() -> None:
    learned()
    (request,) = store.load().requests
    other = replace(store.load().skills[FOLDER], name="other", app="com.example.other")
    same = replace(request, lines=(replace(request.lines[-1], text="other", raw=""),))
    (course,) = told("make a folder called Trips in Notes", [])
    store.update(lambda world: replace(world, skills={**world.skills, "other": other},
                                       requests=(*world.requests, same)))

    course.forget()

    assert [line.text for request in store.load().requests for line in request.lines] == ["other"]


def test_a_skill_already_marked_as_failed_is_not_marked_twice() -> None:
    learned()
    desk = Desk()
    desk.renamed_button = "Create"
    (course,) = told("make a folder called Trips in Notes", ['answer "I could not"\ndone'], desk=desk)
    assert record() == (1, 1)

    course.forget()

    assert record() == (1, 1)


def test_a_forgotten_request_is_planned_again() -> None:
    (course,) = told("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    course.forget()

    report, desk, planner = ask("make a folder called Trips in Notes",
                                ['open_app "Notes"', "press #1", 'type #2 "Trips"\npress #3', "done", NAMING])

    assert report.finished and planner.requests and desk.rows == ["Trips"]
    assert FOLDER in store.load().skills


class CoveredDesk(Desk):
    """Notes shows a dialog that was open before the command."""

    def screen(self) -> Snapshot:
        shown = super().screen()

        return replace(shown, dialog="dialog") if self.app is NOTES else shown


def test_a_skill_that_did_nothing_because_a_dialog_was_open_is_not_to_blame() -> None:
    store.save(World(APPS, {FOLDER: Skill(FOLDER, NOTES["bundle_id"], (parse_line("key cmd+n"),), wins=1)}))
    (course,) = told("a Notes folder", [f'run "{FOLDER}"', "press #1", "done"], desk=CoveredDesk())
    assert course.trace.ran and course.report.finished

    course.forget()

    assert record() == (1, 0)
