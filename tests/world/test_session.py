from __future__ import annotations

import pytest

from runtime.actions import Action
from runtime.revision import Revision
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from runtime.world import store
from runtime.world.hooks import Opening
from runtime.world.schema import App, World
from tests.support.axfakes import CountingAX

from .desk import LEARNING, NAMING, NOTES, Desk, DeskSession, Planner, ask, learned


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> str:
    path = str(tmp_path / "world.yaml")
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", path)
    return path


def test_a_task_done_once_is_done_again_without_the_planner() -> None:
    report, desk, _ = ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    assert report.finished and desk.rows == ["Taxes"]

    again, desk, planner = ask("Make a folder called Trips in Notes.", [])

    assert again.finished and desk.rows == ["Trips"]
    assert planner.requests == []


def test_another_sentence_is_one_planner_turn_with_the_learned_skill() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("I need somewhere in Notes for my trips", ['run "create folder" "Trips"\ndone'])

    assert report.finished and desk.rows == ["Trips"]
    assert len(planner.requests) == 1
    assert any('run "create folder" "{name}"' in note for note in planner.requests[0][1])


def test_several_skills_run_in_one_reply() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("folders for trips and work", ['run "create folder" "Trips"\nrun "create folder" "Work"\ndone'])

    assert report.finished and desk.rows == ["Trips", "Work"] and len(planner.requests) == 1


def test_a_local_planner_chooses_without_being_sent_the_screen() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("I need somewhere in Notes for my trips", ['run "create folder" "Trips"\ndone'], cloud=False)

    assert report.finished and desk.rows == ["Trips"]
    assert [system.startswith("You carry out") for _, _, system in planner.requests] == [True]


def test_a_changed_app_hands_the_task_back_to_the_planner() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    desk = Desk()
    desk.renamed_button = "Create"

    report, desk, planner = ask("make a folder called Trips in Notes", ["press #1", 'type #2 "Trips"\npress #3', "done"], desk=desk)

    assert report.finished and desk.rows == ["Trips"]
    assert len(planner.requests) >= 3
    assert store.load().skills["create folder"].steps[0].line() == 'press button "Create"'


def test_a_skill_the_planner_had_to_finish_is_whole_again_the_next_time() -> None:
    learned()
    desk = Desk()
    desk.confirm = "Create"
    ask("make a folder called Trips in Notes", ["press #3", "done"], desk=desk)
    assert desk.rows == ["Trips"]

    report, desk, planner = ask("make a folder called Work in Notes", [], desk=desk)

    assert report.finished and desk.rows == ["Trips", "Work"]
    assert planner.requests == [] and list(store.load().skills) == ["create folder"]


def test_a_task_that_did_not_end_well_repairs_nothing() -> None:
    learned()
    before = store.load().skills["create folder"].steps
    desk = Desk()
    desk.confirm = "Create"

    report, _, _ = ask("make a folder called Trips in Notes", ["press #3"], desk=desk)

    assert desk.rows == ["Trips"] and not report.finished
    assert store.load().skills["create folder"].steps == before
    assert store.load().skills["create folder"].losses == 1


def test_a_failed_task_that_only_opened_an_app_teaches_nothing() -> None:
    report, _, _ = ask("make a folder called Taxes in Notes", ['open_app "Notes"'])

    assert not report.finished
    assert store.load() == World()


def test_what_was_typed_is_never_stored(world_file: str) -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    with open(world_file, encoding="utf-8") as file:
        assert "taxes" not in file.read().lower()


def test_a_request_learned_in_one_app_is_not_carried_out_in_another() -> None:
    desk = Desk()
    desk.app = NOTES
    ask("make a folder called Taxes", ["press #1", 'type #2 "Taxes"\npress #3', "done", NAMING], desk=desk)
    assert store.load().requests

    _, desk, planner = ask("make a folder called Trips", ['answer "Not here"\ndone'])

    assert desk.ran == [] and planner.requests


def test_a_request_that_already_began_is_not_carried_out_again() -> None:
    learned()
    desk, planner = Desk(), Planner(['answer "It is there"\ndone'])

    DeskSession(desk, planner).handle("make a folder called Trips in Notes", "en", history=['open_app "Notes"'])

    assert desk.ran == [] and planner.requests


def test_a_request_that_began_elsewhere_teaches_the_skill_and_not_the_words() -> None:
    desk, planner = Desk(), Planner([*LEARNING, NAMING])

    DeskSession(desk, planner).handle("make a folder called Taxes in Notes", "en", history=["key cmd+t"])

    assert store.load().skills and not store.load().requests


def test_a_plan_made_before_a_replay_that_failed_is_dropped() -> None:
    learned()
    desk, planner = Desk(), Planner(['answer "I could not"\ndone'])
    desk.confirm = "Create"

    DeskSession(desk, planner).handle("make a folder called Trips in Notes", "en", first_snap=desk.screen(),
                                      first_plan=[Action("press", target=1)])

    assert desk.ran.count("press #1") == 1


@pytest.mark.parametrize("reply", [None, 'run "create folder" "Trips"'])
def test_a_sentence_that_may_not_open_apps_does_not_open_one_with_a_skill(reply: str | None) -> None:
    learned()
    desk, planner = Desk(), Planner([reply or 'answer "No"\ndone', 'answer "No"\ndone'])

    DeskSession(desk, planner).handle("make a folder called Trips in Notes" if reply is None else "folders and trips",
                                      "en", forbid=("open_app", "open_url", "open_path"))

    assert desk.ran == []


def test_a_replay_ends_when_the_words_are_no_longer_the_request() -> None:
    learned()
    desk, planner = Desk(), Planner([])
    session = DeskSession(desk, planner)
    session.revision = Revision()
    run = desk.run
    desk.run = lambda *given, **named: (run(*given, **named), session.revision.change())[0]

    report = session.handle("make a folder called Trips in Notes", "en")

    assert report.stopped and desk.ran == ['open_app "Notes"']


def test_saved_guide_mode_replays_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    learned()
    monkeypatch.setattr("runtime.preferences.mode", lambda: "guide")

    _, desk, _ = ask("make a folder called Trips in Notes", ['answer "Press New folder"\ndone'])

    assert desk.ran == [] and store.load().skills["create folder"].losses == 0


def test_done_after_an_ordinary_line_and_a_named_one_ends_the_task() -> None:
    desk = Desk()
    desk.app = NOTES

    report, desk, planner = ask("a folder called Taxes", ['press #1\ntype textfield "Name" "Taxes"\npress button "OK"\ndone'],
                                desk=desk)

    assert report.finished and desk.rows == ["Taxes"]
    assert [system for _, _, system in planner.requests].count("") == 1


def test_what_an_ordinary_line_brought_up_is_known_when_a_named_line_follows_it() -> None:
    ask("make a folder called Taxes in Notes",
        ['open_app "Notes"', 'press #1\ntype textfield "Name" "Taxes"\npress button "OK"\ndone', NAMING])

    effects = store.load().apps[NOTES["bundle_id"]].effects

    assert effects == {'press button "New folder"': ('textfield "Name"', 'button "OK"')}


class MenuDesk(Desk):
    def screen(self) -> Snapshot:
        shown = super().screen()
        if self.app is NOTES:
            shown.add([Element(1000, "AXMenuItem", "menu", "File > New Folder", shortcut="cmd+n", handle="menu")])
        return shown


def test_a_named_line_after_an_ordinary_one_leaves_each_step_its_own_effect() -> None:
    session = DeskSession(Desk(), Planner(['open_app "Notes"', 'press #1\ntype textfield "Name" "Taxes"', 'done']))
    session.courses = []

    session.handle("make a folder called Taxes in Notes", "en")

    _, opened, typed = session.courses[0].trace.steps
    assert opened.appeared == ('textfield "Name"', 'button "OK"') and typed.appeared == ()


def test_a_command_of_an_app_that_is_not_open_yet_is_in_the_first_plan() -> None:
    store.save(World({NOTES["bundle_id"]: App(NOTES["bundle_id"], "Notes", commands={"File > New Folder": "cmd+n"})}))

    _, desk, planner = ask("new folder in Notes", ['open_app "Notes"\npress menu "File > New Folder"\ndone'], desk=MenuDesk())

    assert any('press menu "File > New Folder" (cmd+n, Notes)' in note for note in planner.requests[0][1])
    assert desk.ran == ['open_app "Notes"', "press #1000"]


def test_a_learned_line_scrolls_the_list_of_the_app_in_front() -> None:
    desk = Desk()
    desk.ax = CountingAX({"row": {"AXParent": "list"}, "list": {"AXRole": "AXScrollArea"}})
    session = DeskSession(desk, Planner([]))

    session._open_course(Opening(Report("en", "open it"), [], 0.0, lambda: False, lambda action: True))

    assert [area.handle for area in session.course.performer.areas_around(["row"])] == ["list"]


@pytest.mark.parametrize(("ending", "ran_before"), [
    ('answer "She called twice"\ndone', []),
    ("done", ['open_app "Notes"']),
])
def test_a_name_the_user_said_stays_out_of_the_file_when_the_words_of_the_request_are_not_kept(
        ending: str, ran_before: list[str]) -> None:
    desk = Desk()
    desk.app, desk.renamed_button = NOTES, "Ana"
    session = DeskSession(desk, Planner(["press #1", 'type #2 "Taxes"\npress #3', ending, ending]))

    report = session.handle("open the shared folder with Ana and add Taxes", "en", history=ran_before)

    world = store.load()
    (skill,) = world.skills.values()
    assert report.finished and desk.rows == ["Taxes"]
    assert skill.steps[0].line() == 'press button "{button}"'
    assert world.requests == () and "Ana" not in store.serialized(world).decode()


@pytest.mark.parametrize(("numbered", "turns", "rows"), [("press #3", 1, ["Taxes"]), ("press #9", 2, [])])
def test_a_numbered_line_after_a_named_one_is_checked_on_the_screen_it_left(
        numbered: str, turns: int, rows: list[str]) -> None:
    desk = Desk()
    desk.app, desk.is_open = NOTES, True

    _, desk, planner = ask("a folder called Taxes", [f'type textfield "Name" "Taxes"\n{numbered}\ndone', "done"], desk=desk)

    assert desk.rows == rows
    assert [system for _, _, system in planner.requests].count("") == turns
