from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.result import DONE, FAILED, Result
from runtime.world.learn import learn
from runtime.world.limits import MAX_STEPS
from runtime.world.record import Trace
from runtime.world.schema import Episode, Outcome, Performed, Request, Skill, World
from tests.world.episodes import FINDER, NOTES, episode, lines, step

OLD = ("key cmd+n", 'type textfield "Name" "{name}"', 'press button "OK"')
RUN = 'run "new folder" "Trips"'
ASK, ELSE = "create a folder named Trips", "somewhere for Trips please"
HEAD = (step("key cmd+n"), step('type textfield "Name" "Trips"'))
CREATE = step('press button "Create"', FINDER, 'row "Trips"', 'button "Share"')


def known(*steps: str, expects: tuple[str, ...] = ('row "{name}"',), wins: int = 5, losses: int = 1,
          run: str = 'run "new folder" "{name}"') -> World:
    parameters = tuple(name for name in ("name",) if "{name}" in " ".join(steps))
    skill = Skill("new folder", FINDER[0], tuple(replace(parse_line(line), raw="") for line in steps), parameters,
                  expects=expects, wins=wins, losses=losses)
    request = Request("create a folder named {name}", "en", (replace(parse_line(run), raw=""),), 1)

    return World(skills={skill.name: skill}, requests=(request,))


def halted(request: str, *steps: Performed | None, done: int = 2, start: int = 0, run: str = RUN) -> Episode:
    return replace(episode(request, *steps, ran=(run,)), broken=(start, start + done))


def steps_after(world: World, task: Episode) -> list[str]:
    return lines(learn(world, task)[0].skills["new folder"].steps)


def test_the_steps_from_the_failed_one_on_are_those_the_planner_took() -> None:
    world, created = learn(known(*OLD), halted(ASK, *HEAD, CREATE))

    (skill,) = world.skills.values()
    assert lines(skill.steps) == [*OLD[:2], 'press button "Create"']
    assert created == () and skill.expects == ('row "{name}"',)
    assert (skill.wins, skill.losses) == (1, 0)
    assert [lines(request.lines) for request in world.requests] == [['run "new folder" "{name}"']]


def test_a_retired_skill_is_trusted_again_once_repaired() -> None:
    world, _ = learn(known(*OLD, wins=1, losses=2), halted(ASK, *HEAD, CREATE))

    assert world.skills["new folder"].is_trusted


def test_a_value_the_planner_typed_is_the_same_parameter() -> None:
    world = known('press button "New"', 'type textfield "Name" "{name}"', 'press button "OK"')

    task = halted(ASK, step('press button "New"'), step('type textfield "Title" "Trips"'), CREATE, done=1)

    after = steps_after(world, task)

    assert after == ['press button "New"', 'type textfield "Title" "{name}"', 'press button "Create"']


def test_what_the_planner_typed_again_or_tried_in_vain_is_left_out() -> None:
    task = halted(ELSE, *HEAD, step('type textfield "Name" "Trips"'), step("scroll down"), CREATE)

    world, created = learn(known(*OLD), task)

    assert lines(world.skills["new folder"].steps) == [*OLD[:2], 'press button "Create"'] and created == ()


def test_steps_after_the_skill_did_its_work_belong_to_another_part() -> None:
    task = halted("folder Trips and show the sidebar", *HEAD, CREATE, step('press button "Sidebar"'))

    world, (other,) = learn(known(*OLD), task)

    assert lines(world.skills["new folder"].steps) == [*OLD[:2], 'press button "Create"']
    assert lines(other.steps) == ['press button "Sidebar"']


def test_a_control_the_user_asked_for_on_the_way_is_not_merged() -> None:
    task = halted("folder Trips and show the sidebar", *HEAD, step('press button "Sidebar"'), CREATE)

    assert steps_after(known(*OLD), task) == list(OLD)


def test_a_step_on_the_value_itself_is_part_of_the_skill() -> None:
    task = halted(ELSE, HEAD[0], step('press row "Trips"'), CREATE, done=1)

    assert steps_after(known(*OLD), task) == ["key cmd+n", 'press row "{name}"', 'press button "Create"']


def test_a_step_added_after_the_last_one_is_part_of_the_skill() -> None:
    task = halted(ELSE, *HEAD, step('press button "OK"'), CREATE, done=3)

    assert steps_after(known(*OLD), task) == [*OLD, 'press button "Create"']


@pytest.mark.parametrize("request_, is_repaired", [(ASK, True), (ELSE, False)])
def test_without_evidence_only_a_request_that_is_the_skill_alone_repairs_it(request_: str, is_repaired: bool) -> None:
    task = halted(request_, *HEAD, step('press button "Create"', FINDER, 'button "Share"'))

    after = steps_after(known(*OLD, expects=('button "Print"',)), task)

    assert after == ([*OLD[:2], 'press button "Create"'] if is_repaired else list(OLD))


def test_a_repaired_skill_expects_what_came_up_now_without_the_users_values() -> None:
    task = halted(ASK, *HEAD, step('press button "Create"', FINDER, 'button "Rename Trips"', 'button "Share"'))

    world, _ = learn(known(*OLD, expects=('button "Print"',)), task)

    assert world.skills["new folder"].expects == ('button "Share"',)


def test_all_the_steps_of_a_request_that_is_the_skill_alone_are_its_own() -> None:
    last = step('press button "Close"', FINDER, 'row "Trips"')

    after = steps_after(known(*OLD), halted(ASK, *HEAD, CREATE, last))

    assert after == [*OLD[:2], 'press button "Create"', 'press button "Close"']


@pytest.mark.parametrize("request_", [ASK, ELSE])
def test_a_skill_whose_effect_was_not_seen_is_not_repaired(request_: str) -> None:
    task = halted(request_, *HEAD, step('press button "Create"', FINDER, 'button "Share"'))

    assert steps_after(known(*OLD), task) == list(OLD)


@pytest.mark.parametrize("rest", [
    (None, CREATE),
    (step('press button "Delete"'), CREATE),
    (step('type textfield "Owner" "Ana"'), CREATE),
    (step('press button "Create"', NOTES, 'row "Trips"'),),
    (step('open_app "Finder"'), CREATE),
    (step('press button "Cancel"'), *HEAD, CREATE),
    (step('type textfield "Code" "{secret.1}"'), CREATE),
    (),
], ids=["gap", "risk", "another value", "another app", "opened app", "started over", "secret", "nothing"])
def test_steps_that_cannot_be_part_of_the_skill_leave_it_as_it_was(rest: tuple[Performed | None, ...]) -> None:
    for request in (ASK, ELSE):
        assert steps_after(known(*OLD), halted(request, *HEAD, *rest)) == list(OLD)


def test_a_request_that_ended_with_a_risk_repairs_nothing_without_evidence() -> None:
    task = halted(ASK, *HEAD, step('press button "Create"', FINDER, 'button "Share"'), step('press button "Delete"'))

    assert steps_after(known(*OLD, expects=()), task) == list(OLD)


def test_a_repair_is_never_longer_than_a_skill_may_be() -> None:
    many = [step(f'press button "Option {number}"') for number in range(MAX_STEPS)]

    assert steps_after(known(*OLD), halted(ASK, *HEAD, *many, CREATE)) == list(OLD)


@pytest.mark.parametrize("edited", [("key cmd+shift+n", *OLD[1:]), ("key cmd+n", 'press button "OK"')],
                         ids=["another first step", "no parameter"])
def test_a_skill_the_user_edited_meanwhile_is_not_repaired(edited: tuple[str, ...]) -> None:
    assert steps_after(known(*edited, expects=()), halted(ASK, *HEAD, CREATE)) == list(edited)


def test_a_repair_that_would_lose_a_parameter_is_not_made() -> None:
    task = halted(ASK, step("key cmd+n"), step('press button "Create"', FINDER, 'button "Share"'), done=1)

    assert steps_after(known(*OLD, expects=()), task) == list(OLD)


def test_a_failure_that_is_not_the_skills_own_repairs_nothing() -> None:
    assert steps_after(known(*OLD), replace(halted(ASK, *HEAD, CREATE), broken=None)) == list(OLD)


def test_a_step_that_only_came_up_late_is_no_repair() -> None:
    world, _ = learn(known(*OLD), halted(ASK, *HEAD, step('press button "OK"', FINDER, 'row "Trips"')))

    assert (world.skills["new folder"].wins, world.skills["new folder"].losses) == (5, 1)


def test_a_last_step_pressed_again_because_it_did_nothing_is_not_kept_twice() -> None:
    world = known('press button "Next"', 'press button "OK"', expects=(), run='run "new folder"')
    task = halted(ASK, step('press button "Next"'), step('press button "Next"'), step('press button "Create"'), done=1,
                  run='run "new folder"')

    assert steps_after(world, task) == ['press button "Next"', 'press button "OK"']


def test_a_switch_that_may_not_have_turned_is_not_built_on() -> None:
    old = ('press row "{name}"', 'press checkbox "Shared"', 'press button "OK"')
    task = halted(ASK, step('press row "Trips"'), step('press checkbox "Shared"'), step('press button "Apply"'))

    assert steps_after(known(*old, expects=('checkbox "Shared" on',)), task) == list(old)


def test_a_state_an_earlier_step_left_is_still_expected() -> None:
    old = ('press checkbox "Shared"', 'type textfield "Name" "{name}"', 'press button "OK"')
    task = halted(ELSE, step('press checkbox "Shared"'), HEAD[1], CREATE)

    world, _ = learn(known(*old, expects=('checkbox "Shared" on', 'row "{name}"')), task)

    skill = world.skills["new folder"]
    assert lines(skill.steps) == [*old[:2], 'press button "Create"']
    assert set(skill.expects) == {'checkbox "Shared" on', 'row "{name}"'}


def test_a_first_step_that_is_gone_is_replaced_with_all_the_others() -> None:
    task = halted(ASK, step('press button "Add"'), HEAD[1], CREATE, done=0)

    assert steps_after(known(*OLD), task) == ['press button "Add"', OLD[1], 'press button "Create"']


@pytest.mark.parametrize("task", [
    halted(ASK, step('press button "Back"'), *HEAD, CREATE, done=0),
    halted(ASK, step('press tab "Tags"'), step('press button "Add"'), HEAD[1], CREATE, done=0, start=1),
], ids=["the first step was behind another screen", "other steps ran before it"])
def test_a_skill_started_from_another_screen_is_not_wrong(task: Episode) -> None:
    assert steps_after(known(*OLD), task) == list(OLD)


def test_a_trace_tells_where_the_last_run_broke_and_only_when_the_skill_was_wrong() -> None:
    trace, failed = Trace(steps=[step("key cmd+t")]), Result(FAILED, RUN)

    trace.performed(parse_line(RUN), Outcome(failed, HEAD, is_at_fault=True))
    trace.performed(parse_line('press button "Create"'), Outcome(Result(DONE, ""), (CREATE,)))
    assert trace.broken == (1, 3)

    trace.performed(parse_line(RUN), Outcome(failed, HEAD))
    assert trace.broken is None
