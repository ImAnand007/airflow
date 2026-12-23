from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from runtime.actions import parse_line
from runtime.files import words
from runtime.files.places import NOT_THEIRS, NOT_WHOLE, OUTSIDE
from runtime.files.work import Done, WorkRefused, work
from tests.files.disk import ClosedDisk, DeafDisk, FakeTrash


def did(disk: FakeTrash, line: str) -> Done:
    action = parse_line(line)

    return work(disk, action.verb, (action.text, *action.arguments))


def refusal(disk: FakeTrash, line: str) -> str:
    with pytest.raises(WorkRefused) as refused:
        did(disk, line)

    return str(refused.value)


def undone(disk: FakeTrash, done: Done) -> None:
    for line in done.undo:
        did(disk, line)


def tree(home: Path) -> dict[str, str]:
    """Every file of the person outside the trash, with what it says; a folder says nothing."""
    return {str(path.relative_to(home)): path.read_text() if path.is_file() else ""
            for path in home.rglob("*") if ".Trash" not in path.parts}


def test_a_file_gets_another_name(home: Path, disk: FakeTrash) -> None:
    done = did(disk, 'rename "~/Downloads/scan.pdf" "Invoice March.pdf"')

    assert (home / "Downloads" / "Invoice March.pdf").read_text() == "a scan"
    assert not (home / "Downloads" / "scan.pdf").exists()
    assert "~/Downloads/Invoice March.pdf" in done.told


@pytest.mark.parametrize(("name", "expected"), [
    ("Invoice", "Invoice.pdf"), ("Invoice 1.2", "Invoice 1.2.pdf"), ("Invoice no. 3", "Invoice no. 3.pdf"),
    ("Invoice.PDF", "Invoice.PDF"), ("Factura Acme S.A", "Factura Acme S.A.pdf"), ("Sr.Gomez", "Sr.Gomez.pdf"),
    ("Informe v.final", "Informe v.final.pdf"), ("Recibo tienda.com", "Recibo tienda.com.pdf"),
    ("Invoice.docx", "Invoice.docx"), ("Factura Acme S.A.", "Factura Acme S.A.pdf"),
])
def test_a_new_name_with_no_extension_keeps_the_one_of_the_file(home: Path, disk: FakeTrash, name: str,
                                                                expected: str) -> None:
    did(disk, f'rename "~/Downloads/scan.pdf" "{name}"')

    assert expected in os.listdir(home / "Downloads")


def test_an_extension_of_its_own_is_kept_though_it_is_not_a_known_one(home: Path, disk: FakeTrash) -> None:
    (home / "Documents" / "level.xyz9").write_text("")

    did(disk, 'rename "~/Documents/level.xyz9" "first.xyz9"')

    assert os.listdir(home / "Documents") == ["first.xyz9"]


def test_a_folder_gets_the_name_as_it_was_said(home: Path, disk: FakeTrash) -> None:
    did(disk, 'rename "~/Documents" "Papers 2.0"')

    assert (home / "Papers 2.0").is_dir()


def test_a_name_may_change_only_its_capital_letters(home: Path, disk: FakeTrash) -> None:
    did(disk, 'rename "~/Downloads/scan.pdf" "Scan.pdf"')

    assert "Scan.pdf" in os.listdir(home / "Downloads") and "scan.pdf" not in os.listdir(home / "Downloads")


def test_a_file_goes_into_a_folder_and_keeps_its_name(home: Path, disk: FakeTrash) -> None:
    did(disk, 'move_file "~/Downloads/scan.pdf" "~/Documents"')

    assert (home / "Documents" / "scan.pdf").read_text() == "a scan"
    assert not (home / "Downloads" / "scan.pdf").exists()


def test_a_whole_folder_goes_into_another(home: Path, disk: FakeTrash) -> None:
    did(disk, 'move_file "~/Downloads" "~/Documents/"')

    assert (home / "Documents" / "Downloads" / "notes.txt").exists()


def test_a_copy_leaves_the_first_one_where_it_was(home: Path, disk: FakeTrash) -> None:
    did(disk, 'copy_file "~/Downloads" "~/Documents"')

    assert (home / "Documents" / "Downloads" / "scan.pdf").exists() and (home / "Downloads" / "scan.pdf").exists()


def test_a_file_is_copied_beside_itself_with_another_name(home: Path, disk: FakeTrash) -> None:
    did(disk, 'copy_file "~/Downloads/scan.pdf" "~/Downloads/scan 2.pdf"')

    assert (home / "Downloads" / "scan 2.pdf").read_text() == "a scan"


def test_a_folder_is_made_with_the_ones_it_goes_in(home: Path, disk: FakeTrash) -> None:
    did(disk, 'make_folder "~/Documents/Trips/2026"')

    assert (home / "Documents" / "Trips" / "2026").is_dir()


def test_a_folder_that_is_there_is_not_made_again(home: Path, disk: FakeTrash) -> None:
    assert not did(disk, 'make_folder "~/Documents"').has_changed


def test_what_goes_to_the_trash_is_still_there(home: Path, disk: FakeTrash) -> None:
    done = did(disk, 'trash "~/Downloads/scan.pdf"')

    assert (home / ".Trash" / "scan.pdf").read_text() == "a scan"
    assert "~/.Trash/scan.pdf" in done.told


@pytest.mark.parametrize("line", [
    'rename "~/Downloads/scan.pdf" "Invoice"',
    'move_file "~/Downloads/scan.pdf" "~/Documents"',
    'move_file "~/Downloads/scan.pdf" "~/Documents/other.pdf"',
    'move_file "~/Downloads" "~/Documents"',
    'copy_file "~/Downloads/scan.pdf" "~/Documents"',
    'make_folder "~/Documents/Trips/2026"',
    'trash "~/Downloads/scan.pdf"',
    'trash "~/Downloads"',
])
def test_the_lines_that_undo_bring_everything_back(home: Path, disk: FakeTrash, line: str) -> None:
    (home / ".Trash" / "scan.pdf").write_text("an older one")
    before = tree(home)

    done = did(disk, line)
    assert tree(home) != before
    undone(disk, done)

    assert tree(home) == before


@pytest.mark.parametrize("line", [
    'rename "~/Downloads/scan.pdf" "notes.txt"',
    'move_file "~/Downloads/notes.txt" "~/Documents"',
    'copy_file "~/Downloads/notes.txt" "~/Documents"',
    'copy_file "~/Downloads/notes.txt" "~/Downloads"',
    'move_file "~/Downloads/notes.txt" "~/Documents/notes.txt"',
])
def test_nothing_goes_over_what_is_there(home: Path, disk: FakeTrash, line: str) -> None:
    (home / "Documents" / "notes.txt").write_text("the ones that matter")
    before = tree(home)

    assert "is already there, and nothing was changed" in refusal(disk, line)
    assert tree(home) == before


def test_a_folder_nobody_made_does_not_give_its_name_to_the_file(home: Path, disk: FakeTrash) -> None:
    before = tree(home)

    told = refusal(disk, 'move_file "~/Downloads/scan.pdf" "~/Documents/Trips"')

    assert "there is no folder ~/Documents/Trips" in told
    assert "there is no folder" in refusal(disk, 'move_file "~/Documents" "~/Papers"')
    assert tree(home) == before


def test_a_folder_does_not_go_into_itself(home: Path, disk: FakeTrash) -> None:
    (home / "Documents" / "Old").mkdir()

    for line in ('move_file "~/Documents" "~/Documents/Old"', 'copy_file "~/Documents" "~/Documents"'):
        assert refusal(disk, line) == words.INTO_ITSELF


def test_a_folder_with_a_name_that_begins_the_same_is_another_one(home: Path, disk: FakeTrash) -> None:
    (home / "Documents 2").mkdir()

    did(disk, 'move_file "~/Documents" "~/Documents 2"')

    assert (home / "Documents 2" / "Documents").is_dir()


@pytest.mark.parametrize(("path", "why"), [
    ("scan.pdf", NOT_WHOLE), ("", NOT_WHOLE), ("/etc/hosts", OUTSIDE), ("~", OUTSIDE), ("~/../other/a.txt", OUTSIDE),
    ("~/Downloads/../../other/a.txt", OUTSIDE), ("/", OUTSIDE), ("~/.ssh/id_rsa", NOT_THEIRS), ("~/.zshrc", NOT_THEIRS),
    ("~/Library/Keychains/login.keychain-db", NOT_THEIRS), ("~/Library", NOT_THEIRS),
    ("~/Documents/.git/config", NOT_THEIRS), ("~/library", NOT_THEIRS), ("~/LIBRARY/Preferences/a.plist", NOT_THEIRS),
    ("~/.Trash", NOT_THEIRS), ("~/.trash", NOT_THEIRS), ("~/Library/Mobile Documents", NOT_THEIRS),
    ("~/Library/Mobile Documents/com~apple~CloudDocs", NOT_THEIRS), ("~/library/cloudstorage/Any", NOT_THEIRS),
])
def test_only_the_files_of_the_person_are_worked_on(home: Path, disk: FakeTrash, path: str, why: str) -> None:
    for verb, others in (("trash", ()), ("make_folder", ()), ("rename", ("b",)), ("copy_file", ("~/Documents",))):
        with pytest.raises(WorkRefused, match=why.replace("(", r"\(").replace(")", r"\)")):
            work(disk, verb, (path, *others))


def test_what_the_person_keeps_in_the_cloud_is_theirs(home: Path, disk: FakeTrash) -> None:
    cloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    cloud.mkdir(parents=True)

    did(disk, f'move_file "~/Downloads/scan.pdf" "{cloud}"')

    assert (cloud / "scan.pdf").exists()

    did(disk, f'rename "{cloud}/scan.pdf" "Invoice"')
    assert (cloud / "Invoice.pdf").exists()


def test_what_a_cloud_folder_put_in_a_trash_of_its_own_is_taken_back(home: Path, disk: FakeTrash) -> None:
    cloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    (cloud / ".Trash").mkdir(parents=True)
    (cloud / ".Trash" / "scan.pdf").write_text("a scan")

    did(disk, f'move_file "{cloud}/.Trash/scan.pdf" "{cloud}"')

    assert (cloud / "scan.pdf").exists()


@pytest.mark.parametrize("folder", ["~/library", "~/LIBRARY/Preferences", "~/Library/Mobile Documents/../Preferences"])
def test_nothing_goes_into_what_belongs_to_the_apps(home: Path, disk: FakeTrash, folder: str) -> None:
    (home / "Library" / "Mobile Documents").mkdir(parents=True)
    (home / "Library" / "Preferences").mkdir()

    assert refusal(disk, f'move_file "~/Downloads/scan.pdf" "{folder}"') == NOT_THEIRS


def test_a_name_written_with_other_capitals_stays_as_the_disk_has_it(home: Path, disk: FakeTrash) -> None:
    if not (home / "Downloads" / "SCAN.pdf").exists():
        pytest.skip("this disk tells capital letters apart")

    did(disk, 'move_file "~/Downloads/SCAN.pdf" "~/Documents"')

    assert os.listdir(home / "Documents") == ["scan.pdf"]
    assert refusal(disk, 'copy_file "~/DOCUMENTS" "~/documents"') == words.INTO_ITSELF


def test_a_folder_is_found_by_the_name_the_person_sees(home: Path, disk: FakeTrash) -> None:
    did(disk, 'move_file "~/Descargas/scan.pdf" "~/Documentos"')

    assert (home / "Documents" / "scan.pdf").exists()


def test_a_folder_that_really_has_that_name_is_the_one(home: Path, disk: FakeTrash) -> None:
    (home / "Documentos").mkdir()

    did(disk, 'move_file "~/Downloads/scan.pdf" "~/Documentos"')

    assert (home / "Documentos" / "scan.pdf").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="a link needs a permission there")
def test_a_link_is_no_way_out(home: Path, disk: FakeTrash) -> None:
    outside = home.parent / "outside"
    outside.mkdir()
    (outside / "a.txt").write_text("theirs")
    (home / "Documents" / "way").symlink_to(outside)

    assert refusal(disk, 'trash "~/Documents/way/a.txt"') == OUTSIDE
    assert refusal(disk, 'move_file "~/Downloads/scan.pdf" "~/Documents/way"') == OUTSIDE

    did(disk, 'trash "~/Documents/way"')
    assert (outside / "a.txt").read_text() == "theirs"


def test_no_pattern_stands_for_several_files(home: Path, disk: FakeTrash) -> None:
    before = tree(home)

    assert "there is nothing at ~/Downloads/*.pdf" in refusal(disk, 'trash "~/Downloads/*.pdf"')
    assert tree(home) == before


@pytest.mark.parametrize("name", ["Documents/scan.pdf", "../scan.pdf", ".scan.pdf", ".."])
def test_a_new_name_is_only_a_name(home: Path, disk: FakeTrash, name: str) -> None:
    assert refusal(disk, f'rename "~/Downloads/scan.pdf" "{name}"') == words.NOT_A_NAME


@pytest.mark.parametrize("line", [
    'rename "~/Downloads/scan.pdf" "Invoice"', 'move_file "~/Downloads/scan.pdf" "~/Documents"',
    'copy_file "~/Downloads/scan.pdf" "~/Documents"', 'make_folder "~/Documents/Trips"', 'trash "~/Downloads/scan.pdf"',
])
def test_what_the_disk_does_not_show_is_not_said_to_be_done(home: Path, line: str) -> None:
    assert refusal(DeafDisk(home), line) == words.NOT_DONE


def test_a_folder_that_is_closed_to_airflow_says_who_can_open_it(home: Path) -> None:
    assert refusal(ClosedDisk(home), 'rename "~/Downloads/scan.pdf" "Invoice"') == words.NOT_ALLOWED
