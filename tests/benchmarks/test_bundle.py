from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from benchmark.bundle import main
from benchmark.shippable import problems
from runtime import me
from runtime.world.shipped import read_shipped
from tests.world.desk import Desk, DeskSession, Planner, ask, learned
from tests.world.shipping import LABELLED, SHORTCUTS, ship

LEARNED = """\
skills:
  create folder:
    app: com.apple.Notes
    does: makes a folder
    parameters: [name]
    steps: ['press button "New folder"', 'type textfield "Name" "{name}"', 'press button "OK"']
    expects: ['row "{name}"']
    wins: 5
    losses: 1
  sort by name: {app: com.apple.Notes, does: sorts the folders, steps: ['press button "Sort"'], wins: 3}
  seldom: {app: com.apple.Notes, does: turns a page, steps: [key cmd+t], wins: 2}
  nameless: {app: com.apple.Notes, steps: [key cmd+b], wins: 3}
  half asked: {app: com.apple.Notes, does: opens the list, steps: [key cmd+l], wins: 3}
  empty the bin: {app: com.apple.Notes, does: empties it, steps: ['press button "Delete all"'], wins: 9}
  of ana: {app: com.apple.Notes, does: opens a place, steps: ['press button "Ana Gomez"'], wins: 9}
  tried: {app: com.apple.Notes, does: opens a tab, steps: [key cmd+y], trial: true}
  elsewhere: {app: com.example.editor, does: writes, steps: [key cmd+n], wins: 9}
requests:
- {ask: 'make a folder called {name}', lang: en, lines: ['run "create folder" "{name}"'], wins: 4}
- {ask: 'creá una carpeta llamada {name}', lang: es, lines: ['run "create folder" "{name}"'], wins: 1}
- {ask: show the list, lang: en, lines: ['run "half asked"'], wins: 1}
- {ask: 'make {name} and sort', lang: en, lines: ['run "create folder" "{name}"', 'run "sort by name"']}
apps:
  com.apple.Notes: {name: Notes, effects: {'press button "New folder"': ['textfield "Name"']}}
  com.example.editor: {name: Editor}
"""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("FREEFALL_ME", str(tmp_path / "me.yaml"))
    (tmp_path / "me.yaml").write_text("name: Ana Gomez\n", encoding="utf-8")
    (tmp_path / "learned.yaml").write_text(LEARNED, encoding="utf-8")
    me.reload()
    yield tmp_path
    me.reload()


def made(folder: Path, *options: str) -> int:
    return main([str(folder / "learned.yaml"), "Notes", str(folder / "notes.yaml"), "--macos", "26.2",
                 "--interfaces", "en", *options])


def test_a_learned_world_becomes_the_file_of_one_app_and_says_what_it_left_out(
        folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert made(folder) == 0

    payload = (folder / "notes.yaml").read_bytes()
    shipped = read_shipped(payload)
    assert problems(payload) == [] and (shipped.interfaces, shipped.macos) == (("en",), "26.2")
    assert list(shipped.world.skills) == ["create folder", "sort by name"]
    assert list(shipped.world.apps) == ["com.apple.Notes"]
    assert [request.lang for request in shipped.world.requests] == ["en", "es"]
    assert b"wins" not in payload and b"Ana" not in payload
    assert capsys.readouterr().out.splitlines() == [
        "left out\tseldom: it worked 2 times",
        "left out\tempty the bin: it holds something of a person, or a step with a risk",
        "left out\tof ana: it holds something of a person, or a step with a risk",
        "left out\ttried: it worked 0 times",
        "left out\tnameless: it does not say what it does",
        "left out\thalf asked: it is not asked for in es",
        "kept\tcreate folder", "kept\tsort by name"]


def test_what_one_mac_learned_runs_a_first_task_on_another(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, folder)
    learned()
    in_spanish = DeskSession(Desk(), Planner(['run "create folder" "Viajes"\ndone']))
    in_spanish.handle("creá una carpeta llamada Viajes en Notes", "es")
    os.replace(folder / "world.yaml", folder / "learned.yaml")
    (folder / "release").mkdir()
    monkeypatch.setenv("FREEFALL_WORLD_BASE", str(folder / "release"))

    assert main([str(folder / "learned.yaml"), "Notes", str(folder / "release" / "notes.yaml"), "--wins", "2",
                 "--macos", "26.2"]) == 0

    report, desk, planner = ask("Make a folder called Trips in Notes", [])
    assert report.finished and desk.rows == ["Trips"] and planner.requests == []


def test_only_skills_that_worked_often_enough_are_kept(folder: Path) -> None:
    assert made(folder, "--wins", "4") == 0

    assert list(read_shipped((folder / "notes.yaml").read_bytes()).world.skills) == ["create folder"]


@pytest.mark.parametrize("options", [["--wins", "99"], ["--macos", "latest"], ["--interfaces", "en-US"]])
def test_nothing_is_written_when_nothing_may_ship(
        folder: Path, capsys: pytest.CaptureFixture[str], options: list[str]) -> None:
    assert made(folder, *options) == 2

    assert "error: " in capsys.readouterr().err
    assert not (folder / "notes.yaml").exists()


def test_a_file_that_is_there_is_never_written_over(folder: Path) -> None:
    (folder / "notes.yaml").write_text("mine", encoding="utf-8")

    assert made(folder) == 2
    assert (folder / "notes.yaml").read_text(encoding="utf-8") == "mine"


def test_a_learned_world_with_an_entry_that_cannot_be_read_is_refused(folder: Path) -> None:
    (folder / "learned.yaml").write_text(LEARNED.replace("steps: [key cmd+l]", "steps: [oops]"), encoding="utf-8")

    assert made(folder) == 2


def test_a_good_file_has_no_problems() -> None:
    assert problems(LABELLED.encode()) == problems(SHORTCUTS.encode()) == []


@pytest.mark.parametrize(("change", "told"), [
    (("verified: ", "since: "), "expected only these fields"),
    (('macos: "26.2"', "macos: 26.2"), "expected a text"),
    (("interfaces: [en]", "interfaces: []"), "interfaces"),
    (("    does: makes a folder\n", ""), "does not say what it does"),
    (("    does: makes a folder\n", "    does: makes a folder\n    trial: true\n"), "on trial"),
    (("    does: makes a folder\n", "    does: makes a folder\n    wins: 3\n"), "record of its runs"),
    (("    - press button \"OK\"", "    - press button \"Send\""), "a step with a risk"),
    (("does: makes a folder", "does: opens /Users/ana/Taxes"), "something of a person"),
    (("  lang: es\n", "  lang: en\n"), "not asked for in es"),
    (("  lang: es\n", "  lang: xx\n"), "not understood"),
    (("    name: Notes\n", ""), "no name"),
    (("File > New Folder", "File > taxes.pdf"), "a map holds something of a person"),
    (("press button \"OK\"", "press #3"), "cannot be read"),
    (("make a folder called {name} in Notes", "make a folder called {name} {name} in Notes"), "not understood"),
])
def test_a_file_that_may_not_ship_says_why(change: tuple[str, str], told: str) -> None:
    assert change[0] in LABELLED

    found = problems(LABELLED.replace(*change, 1).encode())

    assert any(told in problem for problem in found), found
