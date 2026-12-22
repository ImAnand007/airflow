from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world.codec import decode, encode
from runtime.world.learn import learn, learn_from_failure
from runtime.world.limits import MAX_SKILLS_PER_APP
from runtime.world.match import relevant
from runtime.world.schema import Performed, Request, Skill, World
from tests.world.episodes import NOTES, SAFARI, episode, lines, step

NEW = step('press button "New folder"', NOTES, 'textfield "Name"', 'button "OK"')
NAMED = step('type textfield "Name" "Taxes"', NOTES)
OK = step('press button "OK"', NOTES, 'row "Taxes"', 'row "Medical results"')
MORE = step('press button "More"', NOTES, 'button "Sort"')
SORT = step('press button "Sort"', NOTES, 'button "By date"')
FOLDER = ['press button "New folder"', 'type textfield "Name" "{name}"', 'press button "OK"']


def failed(*steps: Performed | None, known: World = World(),
           request: str = "make a folder called Taxes in Notes") -> World:
    return learn_from_failure(known, episode(request, *steps))


def kept(*steps: Performed | None) -> list[list[str]]:
    return [lines(skill.steps) for skill in failed(*steps).skills.values()]


def pressed(name: str, *appeared: str) -> Performed:
    return step(f'press button "{name}"', NOTES, *appeared)


def test_the_steps_of_a_failed_task_that_were_seen_to_work_are_a_skill_on_trial() -> None:
    world = failed(NEW, NAMED, OK)

    (skill,) = world.skills.values()
    assert (skill.app, lines(skill.steps), skill.parameters) == (NOTES[0], FOLDER, ("name",))
    assert skill.expects == ('row "{name}"',)
    assert skill.is_on_trial and skill.is_trusted and (skill.wins, skill.losses) == (0, 0)


def test_neither_the_request_nor_what_is_the_users_is_stored() -> None:
    world = failed(NEW, NAMED, OK)

    stored = str(encode(world)).lower()
    assert world.skills and world.requests == ()
    assert not [said for said in ("taxes", "make a", "medical") if said in stored]


@pytest.mark.parametrize("control, request_said, next_request", [
    ("New folder", "make a folder called Taxes", "a folder for my trips"),
    ("Nueva carpeta", "creá una carpeta llamada Taxes", "haceme una carpeta para los viajes")])
def test_the_planner_is_shown_it_for_a_request_that_shares_words_with_its_controls(
        control: str, request_said: str, next_request: str) -> None:
    world = failed(replace(NEW, action=pressed(control).action), NAMED, OK, request=request_said)

    assert relevant(world, next_request, "") == tuple(world.skills.values()) != ()


@pytest.mark.parametrize("unseen", [pressed("Close"), pressed("Open", 'row "Holidays"'), NAMED])
def test_what_ends_without_an_effect_that_was_seen_is_cut_back_to_the_last_step_that_has_one(unseen: Performed) -> None:
    assert kept(MORE, SORT, unseen, step("key cmd+b", NOTES)) == [lines([MORE.action, SORT.action])]


def test_a_control_left_in_a_state_is_an_effect() -> None:
    bold = step('press checkbox "Bold"', NOTES, state="on")

    assert kept(pressed("Format"), bold, pressed("Close")) == [['press button "Format"', 'press checkbox "Bold"']]


@pytest.mark.parametrize("steps", [(NEW,), (NEW, NAMED), (pressed("Close"), pressed("Open")), ()])
def test_fewer_than_two_steps_that_were_seen_to_work_teach_no_skill(steps: tuple[Performed, ...]) -> None:
    assert kept(*steps) == []


RISKY = "Delete", "Eliminar", "Send", "Enviar", "Place order", "Pay now"


@pytest.mark.parametrize("end", [
    None, *(pressed(name, 'button "Done"') for name in RISKY),
    step('type textfield "Password" "hunter2"', NOTES, 'button "Done"'),
    step('type textfield "Email" "{me.email}"', NOTES, 'button "Done"'),
])
def test_a_step_that_may_not_be_stored_ends_the_skill_and_nothing_after_it_is_kept(end: Performed | None) -> None:
    after = pressed("Done", 'button "Next"'), pressed("Next", 'button "Finish"')

    assert kept(MORE, SORT, end, *after) == [lines([MORE.action, SORT.action])]
    assert kept(end, *after) == []


NEXT, BACK = pressed("Next", 'button "Finish"'), pressed("Back", 'button "Start"')
GENERAL, SOUND = (step(f'press tab "{name}"', NOTES, f'button "{name} help"', state="on")
                  for name in ("General", "Sound"))


@pytest.mark.parametrize("rest", [
    (NEXT, NEXT, NEXT), (NEXT, BACK, NEXT, BACK), (GENERAL, SOUND, GENERAL), (NEXT, None, NEXT),
    (NEXT, step('open_app "Safari"', SAFARI), step('open_app "Notes"', NOTES), NEXT),
])
def test_what_a_task_did_over_and_all_after_it_is_left_out(rest: tuple[Performed | None, ...]) -> None:
    assert kept(MORE, SORT, *rest) == [lines([MORE.action, SORT.action])]


def test_a_task_that_was_started_over_teaches_no_skill() -> None:
    assert kept(NEW, NAMED, OK, MORE, SORT, NEW) == []


def test_a_step_the_next_one_replaces_is_left_out() -> None:
    assert kept(NEW, step('press textfield "Name"', NOTES), NAMED, OK) == [FOLDER]


def test_each_app_of_the_task_leaves_its_own_steps() -> None:
    page = step("key cmd+l", SAFARI), step('type textfield "Address" "cats"', SAFARI, 'button "Reload"')

    world = failed(MORE, SORT, step('open_app "Safari"', SAFARI), *page)

    assert {skill.app: len(skill.steps) for skill in world.skills.values()} == {NOTES[0]: 2, SAFARI[0]: 2}
    assert world.apps[SAFARI[0]].name == "Safari"        # the name that opens it, though a page leaves no effects


@pytest.mark.parametrize("record", [{"wins": 3}, {"wins": 1, "losses": 2}, {"is_on_trial": True}])
def test_a_skill_that_is_already_known_is_left_as_it_was(record: dict[str, int | bool]) -> None:
    known = Skill("create folder", NOTES[0], tuple(map(parse_line, FOLDER)), ("name",),
                  expects=('row "{name}"', 'button "Z"'))
    known = replace(known, **record)

    assert failed(NEW, NAMED, OK, known=World(skills={known.name: known})).skills == {known.name: known}


def test_a_full_app_gives_up_a_skill_on_trial_before_one_that_worked() -> None:
    worked = {f"skill {number}": Skill(f"skill {number}", NOTES[0], (parse_line(f"key cmd+{number}"),), wins=1)
              for number in range(MAX_SKILLS_PER_APP)}

    world, _ = decode(encode(failed(NEW, NAMED, OK, known=World(skills=worked))))

    assert world.skills.keys() == worked.keys()


def test_the_same_steps_in_a_task_that_ended_well_end_the_trial_with_what_was_seen_then() -> None:
    trial = failed(NEW, NAMED, OK)

    world, created = learn(trial, episode("make a folder called Trips in Notes", NEW,
                                          step('type textfield "Name" "Trips"', NOTES),
                                          step('press button "OK"', NOTES, 'button "Share"')))

    (skill,) = world.skills.values()
    assert (skill.is_on_trial, skill.wins, skill.expects) == (False, 1, ('button "Share"',))
    assert created == (skill,) and world.requests


def test_a_request_with_a_skill_on_trial_gives_way_to_one_that_is_proven() -> None:
    trial = Skill("short", NOTES[0], (parse_line('press button "Go"'),), is_on_trial=True)
    asked = Request("show the sidebar", "en", (parse_line('run "short"'),), wins=1)

    world, (skill,) = learn(World(skills={trial.name: trial}, requests=(asked,)), episode(asked.ask, MORE, SORT))

    assert [line.text for request in world.requests for line in request.lines] == [skill.name]


def test_a_trial_survives_the_file_and_a_person_can_read_it_there() -> None:
    world = failed(NEW, NAMED, OK)

    document = encode(world)

    assert decode(document) == (world, True)
    assert [entry["trial"] for entry in document["skills"].values()] == [True]
