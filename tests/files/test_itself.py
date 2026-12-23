from __future__ import annotations

import os
import unicodedata
from pathlib import Path

import pytest

from runtime.files import words
from tests.files.disk import FakeTrash
from tests.files.test_work import did, refusal, tree


@pytest.mark.parametrize("destination", ["~/Downloads", "~/Downloads/notes.txt"])
def test_a_copy_over_itself_never_sends_the_only_one_to_the_trash(home: Path, disk: FakeTrash,
                                                                  destination: str) -> None:
    before = tree(home)

    told = refusal(disk, f'copy_file "~/Downloads/notes.txt" "{destination}"')

    assert told == words.ITSELF.format(path="~/Downloads/notes.txt") and "trash" not in told
    assert tree(home) == before


def test_the_way_told_to_have_a_second_folder_beside_the_first_ends_in_one(home: Path, disk: FakeTrash) -> None:
    (home / "Documents" / "Old").mkdir()
    (home / "Documents" / "Old" / "letter.txt").write_text("a letter")

    told = refusal(disk, 'copy_file "~/Documents/Old" "~/Documents"')
    assert told == words.FOLDER_ITSELF.format(path="~/Documents/Old") and "whole path" not in told

    for line in ('copy_file "~/Documents/Old" "~/Downloads"', 'rename "~/Downloads/Old" "Old 2"',
                 'move_file "~/Downloads/Old 2" "~/Documents"'):
        did(disk, line)

    assert sorted(os.listdir(home / "Documents")) == ["Old", "Old 2"]
    assert os.listdir(home / "Documents" / "Old 2") == ["letter.txt"]
    assert "Old" not in os.listdir(home / "Downloads")


def test_a_file_is_not_in_its_own_way_when_its_folder_has_other_capitals(home: Path, disk: FakeTrash) -> None:
    if not (home / "downloads").exists():
        pytest.skip("this disk tells capital letters apart")

    assert did(disk, 'move_file "~/downloads/scan.pdf" "~/Downloads"').told == words.ALREADY_THERE

    did(disk, 'move_file "~/Downloads/scan.pdf" "~/Downloads/SCAN.pdf"')
    assert sorted(os.listdir(home / "Downloads")) == ["SCAN.pdf", "notes.txt"]


def test_a_folder_does_not_go_into_itself(home: Path, disk: FakeTrash) -> None:
    (home / "Documents" / "Old").mkdir()

    for line in ('move_file "~/Documents" "~/Documents/Old"', 'copy_file "~/Documents" "~/Documents"'):
        assert refusal(disk, line) == words.INTO_ITSELF


def test_a_folder_with_a_name_that_begins_the_same_is_another_one(home: Path, disk: FakeTrash) -> None:
    (home / "Documents 2").mkdir()

    did(disk, 'move_file "~/Documents" "~/Documents 2"')

    assert (home / "Documents 2" / "Documents").is_dir()


@pytest.mark.parametrize("verb", ["move_file", "copy_file"])
def test_a_folder_does_not_go_into_itself_when_the_accents_of_both_paths_are_written_two_ways(
        home: Path, disk: FakeTrash, verb: str) -> None:
    composed, split = (unicodedata.normalize(form, "Año") for form in ("NFC", "NFD"))
    (home / composed / "Old").mkdir(parents=True)
    if not (home / split).exists():
        pytest.skip("this disk tells the two forms of a name apart")

    before = tree(home)

    assert refusal(disk, f'{verb} "~/{composed}" "~/{split}/Old"') == words.INTO_ITSELF
    assert tree(home) == before
