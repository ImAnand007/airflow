from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.actions import parse, parse_line
from runtime.errors import BrainError
from runtime.guide.gate import GuideBrain
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.planner import Call
from runtime.world import name
from runtime.world.name import Renamed, choose, name_skills, renamed
from runtime.world.schema import Request, Skill, World

FOLDER = Skill("press new folder", "com.apple.finder",
               (parse_line('press button "New Folder"'), parse_line('type textfield "Name" "{text}"')),
               ("text",), expects=('row "{text}"',), wins=2)
DOWNLOADS = Skill("press downloads", "com.apple.finder", (parse_line('press button "Downloads"'),))
REPORT = SimpleNamespace(transcript="create a folder called Taxes", lang="en")
TEMPLATE = "create a folder called {text}"


class FullBrain:
    """A planner that takes every optional argument, like the chat planners."""

    def __init__(self, reply: str = "", error: BrainError | None = None) -> None:
        self.reply, self.error, self.asked = reply, error, []
        self.last, self.origin = Call(), "the live window"

    def plan(self, lang, transcript, snap, history, notes=None, conversation=None, picture=None, system=None,
             tier=None):
        self.last = Call(provider="openrouter", text=self.reply)
        self.asked.append(SimpleNamespace(lang=lang, transcript=transcript, history=history, notes=notes,
                                          system=system, tier=tier, origin=self.origin))
        yield from parse(self.reply)
        if self.error is not None:
            raise self.error


class NotesBrain(FullBrain):
    """A planner behind a subscription program: notes, but its own system text."""

    def plan(self, lang, transcript, snap, history, notes=None):
        yield from super().plan(lang, transcript, snap, history, notes)


class BareBrain(FullBrain):
    def plan(self, lang, transcript, snap, history):
        yield from super().plan(lang, transcript, snap, history)


def named(reply: str, *skills: Skill) -> tuple[Renamed, ...]:
    return name_skills(FullBrain(reply), REPORT.transcript, "en", skills or (FOLDER,))


def test_a_new_skill_gets_the_name_parameters_and_description_of_the_reply() -> None:
    changes = named('note "1 create folder(name): makes a folder in the front window"\n'
                    'note "2 show downloads: opens the downloads folder"', FOLDER, DOWNLOADS)

    assert changes == (Renamed("press new folder", "create folder", ("name",), "makes a folder in the front window"),
                       Renamed("press downloads", "show downloads", (), "opens the downloads folder"))


@pytest.mark.parametrize("line", [
    "create folder(name): makes a folder",
    "0 create folder(name): makes a folder",
    "2 create folder(name): makes a folder",
    "1 create folder: makes a folder",
    "1 create folder(name, name): makes a folder",
    "1 create folder(file name): makes a folder",
    "1 create folder(me.email): makes a folder",
    "1 create folder(name):",
    "1 create {name}(name): makes a folder",
    "1 create folder(name): types {secret.1}",
    f"1 create folder(name): {'x' * 121}",
    f"1 {'x' * 60}(name): makes a folder",
])
def test_an_invalid_name_is_left_out(line: str) -> None:
    assert named(f'note "{line}"') == ()


def test_only_note_lines_name_a_skill() -> None:
    assert named('press #1\nanswer "1 create folder(name): makes a folder"\ndone') == ()


def test_a_planner_that_fails_leaves_the_names_as_they_are() -> None:
    brain = FullBrain('note "1 create folder(name): makes a folder"', BrainError("offline"))

    assert name_skills(brain, "", "en", (FOLDER,)) == ()


def test_naming_never_changes_the_state_of_the_live_planner() -> None:
    brain = FullBrain('note "1 create folder(name): makes a folder"')
    before = brain.last

    name_skills(brain, REPORT.transcript, "en", (FOLDER,))

    assert brain.last is before
    assert brain.origin == "the live window"
    assert brain.asked[0].origin is None


def test_naming_reaches_the_planner_behind_the_wrappers_of_a_live_turn() -> None:
    brain = FullBrain('note "1 create folder(name): makes a folder"')
    before = brain.last

    changes = name_skills(GuideBrain(brain, lambda: True), REPORT.transcript, "en", (FOLDER,))

    assert changes and brain.last is before
    assert brain.asked[0].system == name.prompt("name")


def test_naming_goes_through_the_real_dispatch_and_leaves_its_planner_alone(tmp_path: Path) -> None:
    primary = FullBrain('note "1 create folder(name): makes a folder"')
    primary.sees_content = True
    measurement = SimpleNamespace(sent=lambda: None, model=lambda event: None)
    allowance = Allowance(tmp_path / "usage.sqlite3")
    dispatch = VisualDispatch(primary, Controls(Policy(), allowance, measurement, lambda: True))
    before, primary_before = dispatch.last, primary.last

    changes = name_skills(dispatch, TEMPLATE, "en", (FOLDER,))

    assert [change.name for change in changes] == ["create folder"]
    assert primary.asked[0].system == name.prompt("name")
    assert dispatch.last is before and primary.last is primary_before


def test_the_steps_are_sent_as_an_untrusted_note_and_the_instructions_as_the_system_text() -> None:
    brain = FullBrain()

    name_skills(brain, TEMPLATE, "en", (FOLDER,))

    asked = brain.asked[0]
    assert asked.notes == ['1 press new folder(text)\n  press button "New Folder"\n  type textfield "Name" "{text}"']
    assert (asked.system, asked.transcript, asked.tier) == (name.prompt("name"), TEMPLATE, "fast")


def test_what_the_user_said_is_never_sent_because_a_name_could_repeat_it() -> None:
    brain = FullBrain()

    name_skills(brain, REPORT.transcript, "en", (FOLDER,))

    assert "Taxes" not in str(brain.asked[0])


@pytest.mark.parametrize("planner", [NotesBrain, BareBrain])
@pytest.mark.parametrize("wrap", [lambda brain: brain, lambda brain: GuideBrain(brain, lambda: False)])
def test_a_planner_that_takes_no_instructions_is_asked_neither_to_choose_nor_to_name(planner, wrap) -> None:
    brain = planner('run "create folder" "Taxes"\ndone')

    assert list(choose(wrap(brain), REPORT, "")) == []
    assert name_skills(wrap(brain), TEMPLATE, "en", (FOLDER,)) == ()
    assert brain.asked == []


def test_a_choice_streams_the_run_lines_and_done() -> None:
    brain = FullBrain('run "create folder" "Taxes"\ndone')

    lines = [action.line() for action in choose(brain, REPORT, 'run "create folder" "{name}"')]

    assert lines == ['run "create folder" "Taxes"', "done"]
    assert brain.asked[0].system == name.prompt("choose")
    assert brain.asked[0].notes == ['run "create folder" "{name}"']


@pytest.mark.parametrize("reply", ["look", 'press button "Delete"\ndone', "key cmd+q"])
def test_a_choice_that_is_not_a_learned_skill_ends_there(reply: str) -> None:
    assert list(choose(FullBrain(reply), REPORT, "")) == []


def test_a_choice_that_fails_keeps_what_was_already_said() -> None:
    brain = FullBrain('run "create folder" "Taxes"', BrainError("offline"))

    assert [action.verb for action in choose(brain, REPORT, "")] == ["run"]


def test_a_new_name_reaches_the_steps_the_expected_controls_and_the_requests() -> None:
    known = Request("create a folder called {title}", "en", (parse_line('run "press new folder" "{title}"'),))
    world = World(skills={FOLDER.name: FOLDER}, requests=(known,))

    world = renamed(world, (Renamed(FOLDER.name, "create folder", ("name",), "makes a folder"),))

    skill = world.skills["create folder"]
    assert list(world.skills) == [skill.name] == ["create folder"]
    assert [step.line() for step in skill.steps] == ['press button "New Folder"', 'type textfield "Name" "{name}"']
    assert (skill.parameters, skill.expects, skill.does, skill.wins) == (
        ("name",), ('row "{name}"',), "makes a folder", 2)
    assert world.requests[0].ask == known.ask
    assert world.requests[0].lines[0].line() == 'run "create folder" "{title}"'


def test_a_new_name_reaches_the_controls_that_are_expected_in_a_state() -> None:
    skill = Skill("toggle", "app", (parse_line('press checkbox "{box}"'),), ("box",), expects=('checkbox "{box}" on',))

    world = renamed(World(skills={"toggle": skill}), (Renamed("toggle", "turn on", ("option",), "turns it on"),))

    assert world.skills["turn on"].expects == ('checkbox "{option}" on',)


def test_swapped_parameter_names_do_not_run_into_each_other() -> None:
    skill = Skill("send", "app", (parse_line('type textfield "To" "{a}"'), parse_line('type textfield "Text" "{b}"')),
                  ("a", "b"))

    world = renamed(World(skills={"send": skill}), (Renamed("send", "send note", ("b", "a"), "sends"),))

    assert [step.text for step in world.skills["send note"].steps] == ["{b}", "{a}"]


def test_a_name_that_is_taken_keeps_the_old_one_and_never_replaces_the_other_skill() -> None:
    world = World(skills={FOLDER.name: FOLDER, DOWNLOADS.name: DOWNLOADS})

    world = renamed(world, (Renamed(DOWNLOADS.name, FOLDER.name, (), "opens downloads"),))

    assert world.skills[FOLDER.name] == FOLDER
    assert world.skills[DOWNLOADS.name].does == "opens downloads"


def test_a_skill_that_changed_meanwhile_is_not_renamed() -> None:
    world = World(skills={FOLDER.name: FOLDER})

    assert renamed(world, (Renamed("gone", "x", (), ""), Renamed(FOLDER.name, "create folder", (), ""))) == world
