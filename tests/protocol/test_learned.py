from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import me, wire
from runtime.actions import parse_line
from runtime.learned import handle_learned
from runtime.world import layers, store
from runtime.world.schema import App, Skill, World
from tests.support.server_fakes import FakeService, factory_for
from tests.support.server_harness import Harness
from tests.world.shipping import LABELLED, SHORTCUTS, ship

FINDER, NOTES, OTHER = "com.apple.finder", "com.apple.Notes", "com.example.other"


def skill(name: str, app: str, **fields: int) -> Skill:
    steps = tuple(replace(parse_line(line), raw="") for line in ("key cmd+n", f'press button "{name}"'))

    return Skill(name, app, steps, wins=1, **fields)


KNOWN = World({FINDER: App(FINDER, "Finder"), NOTES: App(NOTES, "Notes")},
              {one.name: one for one in (skill("new note", NOTES), skill("new folder", FINDER),
                                         skill("new tag", FINDER), skill("sort", OTHER),
                                         skill("broken", FINDER, losses=4))})
APPS = (wire.LearnedApp("Finder", 2), wire.LearnedApp(OTHER, 1), wire.LearnedApp("Notes", 1))


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    ship(monkeypatch, tmp_path)
    monkeypatch.setenv("FREEFALL_ME", str(tmp_path / "me.yaml"))
    me.reload()
    store.save(KNOWN)
    yield tmp_path
    me.reload()


def answer(request: wire.LearnedList | wire.LearnedExport | wire.LearnedImport) -> object:
    sent: list[object] = []
    handle_learned(request, sent.append)

    (only,) = sent
    assert wire.decode(wire.encode(only)) == only
    return only


def test_what_is_known_is_told_by_app_without_the_skills_that_stopped_working(folder: Path) -> None:
    assert answer(wire.LearnedList()) == wire.Learned(store.location(), APPS, 0)


def test_the_core_answers_a_client_that_asks(folder: Path) -> None:
    with Harness(factory_for(FakeService())) as harness:
        harness.pipe.feed({"v": 1, "type": "learned_list"})
        told = harness.records.wait_for(lambda record: isinstance(record, wire.Learned))

    assert told == wire.Learned(store.location(), APPS, 0)


def test_nothing_learned_is_an_empty_answer(folder: Path) -> None:
    store.clear()

    assert answer(wire.LearnedList()) == wire.Learned(store.location(), (), 0)


def test_what_came_with_the_app_is_counted_apart_and_a_skill_the_person_has_is_not_counted_twice(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, tmp_path, LABELLED, SHORTCUTS)
    store.save(KNOWN)

    assert answer(wire.LearnedList()) == wire.Learned(store.location(), APPS, 2)

    layers.update(lambda world: replace(world, skills={
        **world.skills, "create folder": world.skills["create folder"].scored(True)}))

    told = answer(wire.LearnedList())
    assert told.shipped == 1 and wire.LearnedApp("Notes", 2) in told.apps


def test_an_export_and_an_import_say_how_many_skills_went_and_came(folder: Path) -> None:
    file = str(folder / "shared.yaml")

    assert answer(wire.LearnedExport(file)) == wire.Learned(store.location(), APPS, 0, 4)
    assert answer(wire.LearnedImport(file)) == wire.Learned(store.location(), APPS, 0, 0)

    store.save(replace(KNOWN, skills={"sort": KNOWN.skills["sort"]}))
    assert answer(wire.LearnedImport(file)) == wire.Learned(store.location(), APPS, 0, 3)


@pytest.mark.parametrize("refused", [wire.LearnedImport("missing.yaml"), wire.LearnedExport("world.yaml")])
def test_a_file_that_cannot_be_used_is_an_error_the_core_survives(
        folder: Path, monkeypatch: pytest.MonkeyPatch, refused: wire.LearnedImport | wire.LearnedExport) -> None:
    monkeypatch.chdir(folder)

    said = answer(refused)

    assert isinstance(said, wire.Error) and said.message and not said.fatal
    assert store.load() == KNOWN
