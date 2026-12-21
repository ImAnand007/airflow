from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world.codec import decode, encode
from runtime.world.learn import learn
from runtime.world.schema import Episode, Request, Skill, World
from tests.world.episodes import FINDER, NOTES, SAFARI, TERMINAL, episode, folder, lines, note, search, step


def only(world: World) -> tuple[Skill, Request]:
    (skill,), (request,) = world.skills.values(), world.requests
    return skill, request


def test_a_new_folder_becomes_a_skill_with_its_name_as_a_parameter() -> None:
    world, created = learn(World(), folder("Taxes"))

    skill, request = only(world)
    assert created == (skill,)
    assert lines(skill.steps) == ["key cmd+shift+n", 'type textfield "Name" "{name}"', 'key enter on textfield "Name"']
    assert (skill.app, skill.parameters, skill.wins) == ("com.apple.finder", ("name",), 1)
    assert skill.expects == ('row "{name}"', 'button "Share"')
    assert request.ask == "create a folder named {name}"
    assert lines(request.lines) == [f'run "{skill.name}" "{{name}}"']


@pytest.mark.parametrize("learned", [folder("Taxes"), search("search for cats in Safari", "cats"),
                                     note("new note titled Shopping that says bread", "Shopping", "bread")])
def test_what_is_learned_survives_the_file(learned: Episode) -> None:
    world, _ = learn(World(), learned)

    assert decode(encode(world)) == (world, True)


def test_nothing_the_user_typed_or_owns_is_stored() -> None:
    world, _ = learn(World(), folder("Taxes"))

    assert "Taxes" not in str(encode(world))
    assert "Holidays" not in str(encode(world))


def test_a_note_keeps_its_title_and_its_body_apart() -> None:
    world, _ = learn(World(), note("new note titled Shopping that says bread", "Shopping", "bread"))

    skill, request = only(world)
    assert skill.parameters == ("title", "body")
    assert request.ask == "new note titled {title} that says {body}"
    assert lines(request.lines)[0].endswith('"{title}" "{body}"')


def test_a_search_drops_the_line_that_only_opens_its_app() -> None:
    world, _ = learn(World(), search("buscá gatos en Safari", "gatos", lang="es"))

    skill, request = only(world)
    assert lines(skill.steps)[0] == "key cmd+l"
    assert skill.expects == ('button "Reload"',)
    assert request.ask == "buscá {address} en Safari"
    assert lines(request.lines) == ['open_app "com.apple.Safari"', f'run "{skill.name}" "{{address}}"']


def test_a_value_used_twice_is_one_parameter() -> None:
    world, _ = learn(World(), episode("create and open the folder Taxes", step('type textfield "Name" "Taxes"'),
                                      step('open row "Taxes"', FINDER, 'button "Back"')))

    skill, request = only(world)
    assert skill.parameters == ("name",)
    assert lines(skill.steps) == ['type textfield "Name" "{name}"', 'open row "{name}"']
    assert request.ask == "create and open the folder {name}"


def test_values_that_were_equal_once_are_not_taken_for_one_when_they_differ() -> None:
    world, _ = learn(World(), note("new note titled bread", "bread", "bread"))

    world, created = learn(world, note("new note titled Shopping that says bread", "Shopping", "bread"))

    assert [len(skill.parameters) for skill in world.skills.values()] == [1, 2]
    assert len(created) == 1


def test_a_second_run_improves_the_skill_and_the_request_instead_of_copying_them() -> None:
    world, _ = learn(World(), folder("Taxes"))

    world, created = learn(world, folder("Photos"))

    skill, request = only(world)
    assert created == ()
    assert (skill.wins, request.wins) == (2, 2)


def test_a_skill_renamed_since_is_still_recognized() -> None:
    renamed = Skill("create folder", FINDER[0], tuple(parse_line(line) for line in (
        "key cmd+shift+n", 'type textfield "Name" "{folder}"', 'key enter on textfield "Name"')), ("folder",))

    world, created = learn(World(skills={"create folder": renamed}), folder("Taxes"))

    assert created == ()
    assert lines(world.requests[0].lines) == ['run "create folder" "{folder}"']


def test_the_same_steps_in_another_app_are_another_skill() -> None:
    world, _ = learn(World(), episode("", step("key cmd+n")))

    world, created = learn(world, episode("", step("key cmd+n", NOTES)))

    assert len(world.skills) == 2
    assert created[0].app == NOTES[0]


def test_a_gap_discards_its_app_and_the_request_but_not_the_other_app() -> None:
    task = episode("make the folder Taxes and a note titled Plan", step("key cmd+shift+n"), None,
                   step('type textfield "Name" "Taxes"'), step('open_app "Notes"', NOTES),
                   step('type textfield "Title" "Plan"', NOTES))

    world, created = learn(World(), task)

    assert [skill.app for skill in created] == [NOTES[0]]
    assert world.requests == ()


def test_the_steps_before_a_gap_are_a_skill_and_those_after_it_are_not() -> None:
    task = episode("new page called Taxes in Notes", step("key cmd+n", NOTES),
                   step('type textfield "Title" "Taxes"', NOTES), None, step('press button "Bold"', NOTES),
                   step('press button "Done"', NOTES))

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ["key cmd+n", 'type textfield "Title" "{title}"']
    assert world.requests == ()


def test_a_step_with_a_risk_ends_a_skill_like_a_gap() -> None:
    task = episode("clean it all up", step("key cmd+a"), step('press button "Select"'), step('press button "Delete"'),
                   step('press button "Close"'))

    _, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ["key cmd+a", 'press button "Select"']


def test_a_gap_between_two_apps_discards_both() -> None:
    world, created = learn(World(), episode("", step("key cmd+n"), None, step("key cmd+n", NOTES)))

    assert (created, world.requests) == ((), ())


@pytest.mark.parametrize("line, app", [
    ('type textfield "Email" "{me.email}"', FINDER),
    ('type textfield "Code" "{secret.1}"', FINDER),
    ('type textfield "Password" "hunter2"', FINDER),
    ('press button "Delete"', FINDER),
    ('press button "Send"', FINDER),
    ('type "ls"', TERMINAL),
])
def test_a_secret_or_a_risky_step_is_never_learned(line: str, app: tuple[str, str]) -> None:
    task = episode("do the usual thing", step("key cmd+n", app), step(line, app, 'button "Ok"'))

    world, created = learn(World(), task)

    assert created == ()
    assert world.requests == ()
    assert "hunter2" not in str(encode(world))


def test_a_content_label_is_a_parameter_as_a_target_and_as_an_expectation() -> None:
    world, _ = learn(World(), episode("open the folder Taxes in Finder",
                                      step('open row "Taxes"', FINDER, 'button "Back"', 'row "2025"', 'tab "Taxes"')))

    skill, request = only(world)
    assert lines(skill.steps) == ['open row "{row}"']
    assert skill.expects == ('button "Back"', 'tab "{row}"')
    assert request.ask == "open the folder {row} in Finder"


def test_a_control_named_after_what_was_typed_is_not_stored() -> None:
    world, created = learn(World(), episode("", step('type textfield "Name" "Taxes"', FINDER, 'button "Rename Taxes"'),
                                            step('press button "Rename Taxes"')))

    assert created == ()
    assert "Taxes" not in str(encode(world))


def test_a_skill_that_ran_is_one_line_of_the_request_and_is_not_scored_again() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))
    task = folder("Photos", "make the folder Photos and share it")
    task = replace(task, steps=(*task.steps, step('press button "Info"')),
                   ran=(parse_line(f'run "{skill.name}" "Photos"'),))

    world, created = learn(world, task)

    assert world.skills[skill.name].wins == 1
    assert [action.text for action in world.requests[-1].lines] == [skill.name, created[0].name]
    assert lines(created[0].steps) == ['press button "Info"']


def test_a_run_that_stopped_halfway_counts_as_the_steps_it_took() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))

    world, created = learn(world, episode("make me the folder Photos", step("key cmd+shift+n"),
                                          step('press button "Create Photos folder"'),
                                          ran=(f'run "{skill.name}" "Photos"',)))

    assert lines(created[0].steps) == ["key cmd+shift+n", 'press button "Create Photos folder"']


def test_a_task_whose_only_run_did_nothing_teaches_nothing() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))

    assert learn(world, episode("make a folder", ran=(f'run "{skill.name}" "Photos"',))) == (world, ())


def test_effects_keep_controls_without_content_and_the_latest_last() -> None:
    world, _ = learn(World(), folder("Taxes"))
    world, _ = learn(world, episode("", step('open row "Work"', FINDER, 'button "Back"', 'link "Mine"')))
    world, _ = learn(world, episode("", step("key cmd+shift+n", FINDER, 'textfield "Folder name"')))

    app = world.apps[FINDER[0]]
    assert app.name == "Finder"
    assert list(app.effects.items()) == [('key enter on textfield "Name"', ('button "Share"',)),
                                         ('open row "{row}"', ('button "Back"',)),
                                         ("key cmd+shift+n", ('textfield "Folder name"',))]


@pytest.mark.parametrize("control", [
    'tab "Buy milk and eggs"', 'button "Account: ana@example.com"', 'button "Call +54 11 5555 1234"'])
def test_a_control_that_shows_part_of_what_was_typed_or_personal_data_is_not_stored(control: str) -> None:
    world, created = learn(World(), episode("", step('type textarea "Body" "Buy milk and eggs tomorrow"', NOTES,
                                                     control, 'button "Done"')))

    assert created[0].expects == ('button "Done"',)
    assert world.apps[NOTES[0]].effects == {'type textarea "Body" "{body}"': ('button "Done"',)}


def test_a_retired_skill_that_expected_the_wrong_thing_starts_over_with_what_is_seen_now() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))
    retired = replace(skill, expects=('button "Notice"',), wins=1, losses=2)

    world, created = learn(replace(world, skills={skill.name: retired}), folder("Photos"))

    assert created == ()
    assert world.skills == {skill.name: skill}


def test_a_retired_skill_that_expected_the_right_thing_stays_retired() -> None:
    world, (skill,) = learn(World(), folder("Taxes"))

    world, _ = learn(replace(world, skills={skill.name: replace(skill, losses=2)}), folder("Photos"))

    assert not world.skills[skill.name].is_trusted


def test_a_text_typed_in_a_step_that_was_not_kept_is_private_too() -> None:
    task = episode("", None, step('press button "Ana Perez"', NOTES, 'button "Remove Ana Perez"', 'button "Invite"'),
                   private=("Ana Perez",))

    world, created = learn(World(), task)

    assert created == ()
    assert "Ana" not in str(encode(world))


def test_a_label_that_looks_like_content_is_a_parameter_when_pressed_and_dropped_when_seen() -> None:
    task = episode("", step('press tab "salaries-2025.xlsx"', NOTES, 'button "Balance $5,230.10"',
                            'tab "Ana Gomez - offer letter.pdf"', 'button "Print"'))

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ['press tab "{tab}"']
    assert skill.expects == ('button "Print"',)
    assert not any(word in str(encode(world)) for word in ("salaries", "5,230", "Gomez"))


def test_the_pages_of_a_browser_leave_no_effects() -> None:
    world, (skill,) = learn(World(), episode("", step("key cmd+l", SAFARI, 'button "Account of Ana"')))

    assert skill.app == SAFARI[0]
    assert world.apps[SAFARI[0]].effects == {}
