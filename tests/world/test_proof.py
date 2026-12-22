from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world import store
from runtime.world.match import known
from runtime.world.schema import Request, Skill
from runtime.world.share import exported, merged

from .desk import LEARNING, NAMING, NOTES, Desk, Planner, ask
from .test_session import world_file as world_file
from .test_unfinished import REQUESTS, UNFINISHED, attempted

TRIAL = "notes new folder name ok"
RUN = f'run "{TRIAL}" "Trips"'
AGAIN = ['open_app "Notes"', "press #1", 'type #2 "Trips"\npress #3']
OTHER = "I need somewhere in Notes for a new folder of trips"


def on_trial() -> Skill:
    """The skill that a failed task leaves."""
    attempted(UNFINISHED)
    (skill,) = store.load().skills.values()
    assert skill.name == TRIAL and skill.is_on_trial

    return skill


def asking(ask_for: str, lang: str = "en") -> Request:
    """A request that needs that skill, as an edited or an imported file may hold."""
    lines = 'open_app "Notes"', f'run "{TRIAL}" "{{name}}"'

    return Request(ask_for, lang, tuple(map(parse_line, lines)), wins=1)


def test_the_next_task_does_in_one_line_what_the_failed_one_did() -> None:
    on_trial()

    report, desk, planner = ask("make a folder called Trips in Notes", [f"{RUN}\ndone"])

    assert report.finished and desk.rows == ["Trips"] and len(planner.requests) == 1
    assert any(f'run "{TRIAL}" "{{name}}"  press button "New folder"; ' in note for note in planner.requests[0][1])


@pytest.mark.parametrize("lang, request_said, rest", [
    (*REQUESTS[0], ""), (*REQUESTS[0], " and open Safari"), (*REQUESTS[1], ""), (*REQUESTS[1], " y abrí Safari")])
def test_nothing_on_trial_runs_before_the_planner_names_it(lang: str, request_said: str, rest: str) -> None:
    on_trial()
    store.update(lambda world: replace(world, requests=(asking(request_said.replace("Taxes", "{name}"), lang),)))
    desk, planner = Desk(), Planner(['answer "No"\ndone'])

    attempted([], lang, request_said + rest, desk, planner)

    assert store.load().requests and planner.requests and desk.ran == []


def test_a_local_planner_is_not_offered_it_in_its_first_choice_and_sees_it_with_the_screen() -> None:
    on_trial()

    report, desk, planner = ask(OTHER, [f"{RUN}\ndone"], cloud=False)

    assert report.finished and desk.rows == ["Trips"]
    ((_, notes, system),) = planner.requests
    assert system == "" and any(TRIAL in note for note in notes)


def test_a_local_planner_still_chooses_among_the_skills_that_worked() -> None:
    trial = on_trial()
    worked = replace(trial, name="create folder", wins=1, is_on_trial=False)
    store.update(lambda world: replace(world, skills={**world.skills, worked.name: worked}))

    _, desk, planner = ask(OTHER, ['run "create folder" "Trips"\ndone'], cloud=False)

    ((_, notes, system),) = planner.requests
    assert system.startswith("You carry out") and desk.rows == ["Trips"]
    assert "create folder" in notes[0] and TRIAL not in notes[0]


def test_it_runs_by_itself_once_it_worked_in_a_task_that_ended_well() -> None:
    on_trial()
    _, _, planner = ask("make a folder called Trips in Notes", [f"{RUN}\ndone"])
    assert len(planner.requests) == 1                      # nothing is asked to name it

    skill = store.load().skills[TRIAL]
    again, desk, planner = ask("make a folder called Work in Notes", [])

    assert skill.is_proven and skill.wins == 1
    assert again.finished and desk.rows == ["Work"] and planner.requests == []


def test_working_in_a_task_that_failed_too_does_not_end_the_trial() -> None:
    trial = on_trial()

    report, desk, _ = ask(OTHER, [RUN])

    assert not report.finished and desk.rows == ["Trips"]
    assert store.load().skills == {TRIAL: trial}


@pytest.mark.parametrize("ending", [[], ['answer "I could not"\ndone']])
def test_the_first_failure_removes_it(ending: list[str]) -> None:
    on_trial()
    desk = Desk()
    desk.renamed_button = "Create"

    ask(OTHER, [RUN, *ending], desk=desk)

    assert desk.rows == [] and store.load().skills == {}


def test_a_request_that_needs_it_goes_with_it_and_what_the_planner_did_instead_is_learned() -> None:
    on_trial()
    store.update(lambda world: replace(world, requests=(asking("make a folder called {name} in Notes"),)))
    desk = Desk()
    desk.renamed_button = "Create"

    report, _, _ = ask("make a folder called Trips in Notes", [RUN, *AGAIN[1:], "done"], desk=desk)

    (skill,), (request,) = store.load().skills.values(), store.load().requests
    assert report.finished and skill.is_proven and skill.steps[0].line() == 'press button "Create"'
    assert request.lines[-1].text == skill.name != TRIAL


def test_the_planner_doing_the_same_in_a_task_that_ended_well_names_it_as_any_new_skill() -> None:
    on_trial()

    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    (skill,) = store.load().skills.values()
    assert skill.name == "create folder" and skill.is_proven
    assert store.load().requests


@pytest.mark.parametrize("is_written", [True, False])
def test_a_correction_takes_back_what_a_failed_task_taught(is_written: bool) -> None:
    waiting: list[Callable[[], None]] = []
    _, course = attempted(UNFINISHED, defer=None if is_written else waiting.append)
    assert bool(store.load().skills) is is_written

    course.forget()
    for work in waiting:
        work()

    assert store.load().skills == {}


@pytest.mark.parametrize("replies", [[RUN], [f"{RUN}\ndone"], [*AGAIN, "done"], [*AGAIN, "done", NAMING]])
def test_a_correction_after_it_ran_is_its_first_failure(replies: list[str]) -> None:
    on_trial()
    _, course = attempted(replies, request="make a folder called Trips in Notes")
    assert store.load().skills

    course.forget()

    assert store.load().skills == {} and store.load().requests == ()


def test_it_is_never_given_to_another_person() -> None:
    trial = replace(on_trial(), wins=2)                    # as a person may have written it in the file
    world = replace(store.load(), skills={TRIAL: trial}, requests=(asking("a folder for {name}"),))

    shared = exported(world)

    assert (shared.skills, shared.requests) == ({}, ())


def test_what_another_person_shares_does_not_end_the_trial() -> None:
    trial = on_trial()
    asked = Request("a folder for {name}", "en", (parse_line('run "create folder" "{name}"'),))
    theirs = replace(store.load(), skills={"create folder": replace(trial, name="create folder", is_on_trial=False)},
                     requests=(asked,))

    mine = merged(store.load(), theirs)

    assert mine.skills == {TRIAL: trial}
    assert known(mine, "a folder for Trips", "en", NOTES["bundle_id"]) is None
