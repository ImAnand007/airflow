from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action, parse_line
from runtime.world import codec, limits
from runtime.world.fields import fill
from runtime.world.schema import App, Request, Skill, World

FINDER = "com.apple.finder"
STEPS = ("key cmd+shift+n", 'type textfield "Name" "{name}"', 'key enter on textfield "Name"')


def action(line: str) -> Action:
    return replace(parse_line(line), raw="")


def skill(name: str = "create folder", **changes: object) -> Skill:
    made = Skill(name, FINDER, tuple(map(action, STEPS)), ("name",), "makes a folder", ('row "{name}"',), wins=1)
    return replace(made, **changes)


def request(ask: str = "create a folder called {name}", runs: str = "create folder") -> Request:
    return Request(ask, "en", (action('open_app "Finder"'), Action("run", text=runs, arguments=("{name}",))), wins=1)


def world_of(*skills: Skill, requests: tuple[Request, ...] = (), apps: tuple[App, ...] = ()) -> World:
    return World({app.bundle: app for app in apps}, {one.name: one for one in skills}, requests)


def entry(**changes: object) -> dict[str, object]:
    return {"app": FINDER, "parameters": ["name"], "steps": list(STEPS), **changes}


def decoded_skills(**changes: object) -> tuple[dict[str, Skill], bool]:
    world, is_whole = codec.decode({"skills": {"good": entry(), "changed": entry(**changes)}})
    assert "good" in world.skills

    return world.skills, is_whole


def test_a_world_survives_being_written_and_read() -> None:
    finder = App(FINDER, "Finder", {"key cmd+shift+n": ('textfield "Name"',)}, {"File > New Folder": "cmd+shift+n"})
    quoted = skill('say "hi"', steps=(action(r'press button "Save \"as\"…"'),), parameters=(), expects=())
    world = replace(world_of(skill(losses=1), quoted, requests=(request(),), apps=(finder,)), taken=("write note",))

    assert codec.decode(codec.encode(world)) == (world, True)


def test_a_skill_keeps_the_state_it_expects_a_control_in() -> None:
    stated = skill(expects=('checkbox "{name}" on', 'switch "Sync" off', 'button "turn it on"'))

    assert codec.decode(codec.encode(world_of(stated))) == (world_of(stated), True)


def test_every_value_takes_its_place_once_and_a_brace_in_it_is_only_text() -> None:
    line = Action("type", text="{a} {b} {c}", kind="textfield", label="{b}", arguments=("{a}",))

    assert fill(line, {"a": "{b}", "b": "x"}) == Action("type", text="{b} x {c}", kind="textfield", label="x",
                                                        arguments=("{b}",))
    assert fill(Action("done"), {"a": "x"}).text is None


def test_steps_are_written_as_action_lines() -> None:
    document = codec.encode(world_of(skill()))

    assert document["skills"]["create folder"]["steps"] == list(STEPS)


def test_the_words_of_the_line_an_action_came_from_do_not_change_it() -> None:
    spaced = skill(steps=(parse_line('  press   button "Save"'),), parameters=(), expects=())

    world, _ = codec.decode(codec.encode(world_of(spaced)))

    assert world.skills["create folder"].steps == (action('press button "Save"'),)


@pytest.mark.parametrize("changes", [
    {"steps": [*STEPS, "press the save button"]},
    {"steps": [*STEPS, "press #4"]},
    {"steps": [*STEPS, 'run "another skill"']},
    {"steps": [*STEPS, 7]},
    {"steps": []},
    {"steps": "key enter"},
    {"steps": ["key tab"] * (limits.MAX_STEPS + 1)},
    {"steps": [*STEPS, 'type textfield "Email" "{me.email}"']},
    {"parameters": []},
    {"parameters": ["name", "name"]},
    {"parameters": ["name", "two words"]},
    {"expects": ["the new folder"]},
    {"expects": ['row "{other}"']},
    {"app": None},
    {"does": "one line\nand another"},
    {"wins": -1},
    {"wins": True},
    {"step": ["key enter"]},
])
def test_an_invalid_skill_is_left_out_whole_and_the_rest_is_kept(changes: dict[str, object]) -> None:
    skills, is_whole = decoded_skills(**changes)

    assert list(skills) == ["good"]
    assert not is_whole


def test_fields_left_empty_by_hand_are_defaults() -> None:
    skills, is_whole = decoded_skills(expects=None, wins=0)

    assert skills["changed"].expects == () and skills["changed"].does == ""
    assert is_whole


@pytest.mark.parametrize("line", ['press button "Save"', "key enter", 'run "create folder"', 'run "forgotten" "{name}"'])
def test_a_request_that_cannot_run_as_stored_is_left_out(line: str) -> None:
    broken = replace(request("do it with {name}"), lines=(action(line),))

    world, _ = codec.decode(codec.encode(world_of(skill(), requests=(broken, request()))))

    assert world.requests == (request(),)


def test_a_request_whose_value_is_not_in_the_words_is_left_out() -> None:
    world, is_whole = codec.decode(codec.encode(world_of(skill(), requests=(request("create a folder"),))))

    assert world.requests == ()
    assert not is_whole


def test_one_bad_effect_or_command_does_not_take_its_app_with_it() -> None:
    document = {"apps": {FINDER: {
        "name": "Finder",
        "effects": {"key cmd+n": ['window "Finder"'], "press #3": ['button "Save"'], "key cmd+f": "a field"},
        "commands": {"File > New": "cmd+n", "File > Open": None, "Edit > Undo": 7},
    }}}

    world, is_whole = codec.decode(document)

    assert world.apps[FINDER] == App(FINDER, "Finder", {"key cmd+n": ('window "Finder"',)}, {"File > New": "cmd+n"})
    assert not is_whole


@pytest.mark.parametrize("document", [None, [], "words", {"version": 2}, {"skills": ["one"]}, {"unknown": {}}])
def test_a_document_that_is_not_a_world_is_refused(document: object) -> None:
    with pytest.raises(ValueError):
        codec.decode(document)


def test_a_full_app_drops_its_weakest_skill_and_keeps_the_newest() -> None:
    others = [skill(f"skill {number}", wins=5) for number in range(limits.MAX_SKILLS_PER_APP - 1)]
    failing, newest = skill("failing", wins=2, losses=2), skill("newest", wins=0)
    elsewhere = skill("elsewhere", app="com.apple.mail", wins=0)

    world, is_whole = codec.decode(codec.encode(world_of(elsewhere, failing, *others, newest)))

    assert set(world.skills) == {"elsewhere", "newest", *(one.name for one in others)}
    assert is_whole


def test_the_world_never_holds_more_than_its_limits() -> None:
    skills = [skill(f"skill {number}", app=f"app.{number % 5}") for number in range(limits.MAX_SKILLS + 5)]
    requests = tuple(request(f"make {number} for {{name}}", skills[-1].name) for number in range(limits.MAX_REQUESTS + 5))
    controls = tuple(f'button "{number}"' for number in range(limits.MAX_CONTROLS + 5))
    effects = {f'press button "{number}"': controls for number in range(limits.MAX_EFFECTS_PER_APP + 5)}

    commands = {f"File > {number}": "cmd+n" for number in range(limits.MAX_COMMANDS_PER_APP + 5)}
    finder = App(FINDER, "Finder", effects, commands)

    world, _ = codec.decode(codec.encode(world_of(*skills, requests=requests, apps=(finder,))))

    finder = world.apps[FINDER]
    assert (len(world.skills), len(world.requests)) == (limits.MAX_SKILLS, limits.MAX_REQUESTS)
    assert (len(finder.effects), len(finder.commands)) == (limits.MAX_EFFECTS_PER_APP, limits.MAX_COMMANDS_PER_APP)
    assert all(len(shown) == limits.MAX_CONTROLS for shown in finder.effects.values())


def test_a_request_goes_with_the_skill_that_was_dropped() -> None:
    skills = [skill(f"skill {number}") for number in range(limits.MAX_SKILLS_PER_APP + 1)]

    world, is_whole = codec.decode(codec.encode(world_of(*skills, requests=(request(runs="skill 0"),))))

    assert "skill 0" not in world.skills and world.requests == ()
    assert is_whole


def test_a_field_left_blank_by_hand_is_as_if_it_were_not_there() -> None:
    skills, is_whole = decoded_skills(does=None, wins=None, losses=None)
    world, _ = codec.decode({"version": None, "apps": {FINDER: {"name": None, "effects": None}}})

    assert skills["changed"].does == "" and skills["changed"].wins == 0
    assert is_whole
    assert world.apps[FINDER] == App(FINDER, "")


@pytest.mark.parametrize("control", ['button " "', 'button "Save" "text"', "#4", 'row "a" b', 'row "a" on off', "on",
                                     7, None])
def test_what_does_not_read_as_a_control_is_refused(control: object) -> None:
    skills, is_whole = decoded_skills(expects=[control])

    assert list(skills) == ["good"]
    assert not is_whole


def test_a_request_left_behind_by_a_renamed_skill_is_reported_as_unreadable() -> None:
    document = codec.encode(world_of(skill("new folder"), requests=(request(runs="create folder"),)))

    world, is_whole = codec.decode(document)

    assert world.requests == ()
    assert not is_whole


def test_half_an_emoji_in_a_label_costs_its_entry_and_not_the_file() -> None:
    cut = App(FINDER, "Finder", {'press button "Sm\ud83d"': ('button "Save"',), "key cmd+n": ('button "\ud83d"',)})
    broken = skill("broken", steps=(Action("press", kind="button", label="Sm\ud83d"),), parameters=(), expects=())

    world, is_whole = codec.decode(codec.encode(world_of(broken, skill(), apps=(cut,))))

    assert list(world.skills) == ["create folder"]
    assert world.apps[FINDER].effects == {}
    assert not is_whole
