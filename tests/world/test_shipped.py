from __future__ import annotations

from pathlib import Path

import pytest

from runtime.fast import config
from runtime.world.schema import App, World
from runtime.world.shipped import read_shipped, shipped
from tests.world.episodes import lines
from tests.world.shipping import LABELLED, SHORTCUTS, ship


def test_the_files_of_the_folder_are_known_in_the_language_they_were_verified_in(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, tmp_path, LABELLED, SHORTCUTS, interface="en-AR")

    known = shipped()

    assert list(known.skills) == ["create folder", "write note"] and len(known.requests) == 4
    assert known.apps["com.apple.Notes"].commands == {"File > New Folder": "cmd+shift+n"}
    assert shipped() is known


@pytest.mark.parametrize("interface", ["es-AR", "xx"])
def test_only_a_skill_that_names_no_control_is_known_in_another_language_and_nothing_with_a_label_is(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interface: str) -> None:
    ship(monkeypatch, tmp_path, LABELLED, SHORTCUTS, interface=interface)

    known = shipped()

    (skill,) = known.skills.values()
    assert lines(skill.steps) == ["key cmd+n", 'type "{text}"'] and skill.expects == ('row "{text}"',)
    assert [request.lang for request in known.requests] == ["en", "es"]
    assert known.apps["com.apple.Notes"] == App("com.apple.Notes", "Notes")
    assert known.apps["com.example.editor"] == App("com.example.editor", "Editor")


def test_a_file_that_does_not_say_where_it_was_verified_only_gives_its_shortcuts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    unverified = [text.partition("\n")[2] for text in (LABELLED, SHORTCUTS)]
    ship(monkeypatch, tmp_path, *unverified)

    assert list(shipped().skills) == ["write note"]


def test_the_setting_switches_the_shipped_skills_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, tmp_path, LABELLED)
    assert config()["world"]["bundled"] is True

    monkeypatch.setitem(config(), "world", {"enabled": True, "bundled": False})

    assert shipped() == World()


@pytest.mark.parametrize("damaged", ["skills: [unclosed", "- a list", "version: 9", "verified: {since: 1}"])
def test_a_damaged_file_offers_nothing_and_leaves_the_others(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damaged: str) -> None:
    ship(monkeypatch, tmp_path, damaged, LABELLED)

    assert list(shipped().skills) == ["create folder"]


def test_a_folder_that_is_not_there_offers_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, tmp_path)
    monkeypatch.setenv("FREEFALL_WORLD_BASE", str(tmp_path / "missing"))

    assert shipped() == World()


@pytest.mark.parametrize("added", [
    '- {ask: open it, lang: en, lines: [open_app "com.apple.Notes"]}\n',
    '''- {ask: 'two {name}', lang: en, lines: ['run "create folder" "{name}"', 'run "create folder" "{name}"']}\n''',
])
def test_a_request_that_does_not_run_exactly_one_skill_is_left_out_and_told(added: str) -> None:
    known = read_shipped(LABELLED.replace("requests:\n", f"requests:\n{added}").encode())

    assert len(known.world.requests) == 2 and not known.is_whole
    assert read_shipped(LABELLED.encode()).is_whole
