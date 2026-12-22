from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.actions import parse_line
from runtime.appnotes import store as rules
from runtime.appnotes.schema import AppNote
from runtime.world import layers, limits, store
from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import App, Request, Skill, World
from tests.world.episodes import NOTES, episode, step
from tests.world.shipping import LABELLED, SHORTCUTS, ship

NAME, APP = "create folder", NOTES[0]
SENTENCE = "Make a folder called Trips in Notes"
OWN_STEPS = ("key cmd+shift+n", 'type "{name}"')


@pytest.fixture(autouse=True)
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ship(monkeypatch, tmp_path, LABELLED, SHORTCUTS)
    return tmp_path


def scored(worked: bool, name: str = NAME) -> Callable[[World], World]:
    return lambda world: replace(world, skills={**world.skills, name: world.skills[name].scored(worked)})


def own(name: str, *steps: str, **fields) -> Skill:
    return Skill(name, APP, tuple(replace(parse_line(line), raw="") for line in steps), ("name",), wins=1, **fields)


def asked(ask: str, name: str) -> Request:
    return Request(ask, "en", (replace(parse_line(f'run "{name}" "{{name}}"'), raw=""),), wins=1)


def ran(sentence: str = SENTENCE, lang: str = "en") -> list[str] | None:
    found = known(layers.load(), sentence, lang, APP)
    return None if found is None else [line.line() for line in found]


def test_a_shipped_skill_carries_out_a_first_request_and_is_not_written_by_being_known(base: Path) -> None:
    assert ran() == ['run "create folder" "Trips"']
    assert ran("Creá una carpeta llamada Viajes en Notas", "es") == ['run "create folder" "Viajes"']
    assert not (base / "world.yaml").exists()


def test_what_a_task_teaches_is_written_without_what_came_with_the_app() -> None:
    task = episode("sort the folders", step('press button "Sort"', NOTES, 'button "By name"'))

    layers.update(lambda world: learn(world, task)[0])

    mine = store.load()
    assert len(mine.skills) == len(mine.requests) == 1 and NAME not in mine.skills and mine.taken == ()
    assert mine.apps == {APP: App(APP, "Notes", {'press button "Sort"': ('button "By name"',)})}
    assert ran() is not None


def test_a_shipped_skill_that_worked_moves_to_the_file_with_its_requests() -> None:
    layers.update(scored(True))

    mine = store.load()
    assert mine.skills[NAME].wins == 1 and mine.taken == (NAME,) and mine.apps == {APP: App(APP, "Notes")}
    assert [(request.lang, request.is_shipped) for request in mine.requests] == [("en", False), ("es", False)]
    assert list(layers.load().skills) == [NAME, "write note"] and ran() is not None


def test_a_shipped_skill_that_was_repaired_is_known_only_as_it_is_now() -> None:
    layers.update(lambda world: replace(world, skills={
        **world.skills, NAME: replace(world.skills[NAME], steps=own(NAME, *OWN_STEPS).steps)}))

    assert list(layers.load().skills) == [NAME, "write note"]
    assert layers.load().skills[NAME].steps == own(NAME, *OWN_STEPS).steps


def test_a_shipped_skill_that_fails_twice_is_retired_for_good() -> None:
    layers.update(scored(False))
    assert ran() is not None

    layers.update(scored(False))

    assert store.load().skills[NAME].losses == 2
    assert ran() is None


def test_a_shipped_skill_that_ran_does_not_come_back_once_its_entry_is_deleted() -> None:
    layers.update(scored(True))
    store.update(lambda mine: replace(mine, skills={}))

    assert NAME not in layers.load().skills and ran() is None


def test_a_shipped_request_that_was_not_enough_does_not_come_back() -> None:
    layers.update(lambda world: replace(world, requests=tuple(one for one in world.requests if one.lang != "en")))

    assert ran() is None
    assert ran("Creá una carpeta llamada Viajes en Notas", "es") is not None


def test_new_words_for_a_shipped_skill_keep_it() -> None:
    layers.update(lambda world: replace(world, requests=(*world.requests, asked("new place {name}", NAME))))

    assert NAME in store.load().skills
    assert ran("New place Trips") == ran()


@pytest.mark.parametrize("ask", ["make a folder called {name} in Notes", "create a folder called {name} in Notes"])
def test_a_request_of_the_person_is_heard_before_a_shipped_one(ask: str) -> None:
    store.save(World(skills={"mine": own("mine", *OWN_STEPS)}, requests=(asked(ask, "mine"),)))

    assert ran() == ['run "mine" "Trips"']


def test_a_skill_of_the_person_stands_for_the_shipped_one_with_the_same_steps_also_when_it_was_wrong() -> None:
    steps = [line.line() for line in layers.load().skills[NAME].steps]
    store.save(World(skills={"mine": own("mine", *steps)}))
    assert ran() == ['run "mine" "Trips"'] and NAME not in layers.load().skills

    layers.update(lambda world: replace(world, skills={
        name: skill for name, skill in world.skills.items() if name != "mine"}))

    assert ran() is None and store.load().skills == {}


def test_what_ships_does_not_use_up_the_limits_of_the_person() -> None:
    skills = [replace(own(f"old {number}", f"key cmd+f{number}"), app=f"app.{number % 10}", parameters=())
              for number in range(limits.MAX_SKILLS)]
    store.save(World(skills={skill.name: skill for skill in skills}))

    layers.update(lambda world: world)

    assert len(store.load().skills) == limits.MAX_SKILLS
    assert len(layers.load().skills) == limits.MAX_SKILLS + 2 and ran() is not None


@pytest.mark.parametrize("note", [AppNote(APP, "Notes", "use the list"), AppNote("", "notes", "use the list")])
def test_no_shipped_skill_runs_in_an_app_with_a_rule_of_the_person(note: AppNote) -> None:
    rules.save([note])

    assert list(layers.load().skills) == ["write note"] and ran() is None

    rules.save([])
    assert ran() is not None


def test_nothing_that_ships_is_known_while_the_rules_cannot_be_read(base: Path) -> None:
    (base / "real.json").write_text("{}", encoding="utf-8")
    (base / "notes.json").symlink_to(base / "real.json")

    assert layers.load() == World()
