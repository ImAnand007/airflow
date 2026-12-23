from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import host
from runtime.actions import parse_line
from runtime.executor import DONE, DRY, FAILED, NOOP, REFUSED, STOPPED, Executor
from runtime.safety import AllowAll, DenyAll
from runtime.snapshot import Snapshot
from tests.files.disk import FakeTrash


class NoReader:
    """A window that no one may ask for: a file is worked on with none."""

    ax = None

    def front(self) -> dict[str, object]:
        """Answer for an app that is not the one that was read."""
        return {"pid": 99, "bundle_id": "org.example.other"}


@pytest.fixture(autouse=True)
def this_disk(disk: FakeTrash) -> Iterator[None]:
    host.set_host(SimpleNamespace(files=disk))
    yield
    host.set_host(None)


def ran(line: str, policy: object = "direct", **options: object):
    executor = Executor(NoReader(), policy, **options)
    read = Snapshot(app={"pid": 7, "bundle_id": "org.example.app", "name": "App"}, window="Any")

    return executor.run(parse_line(line), read, "en")


def test_a_line_runs_whatever_window_is_in_front(home: Path) -> None:
    result = ran('rename "~/Downloads/scan.pdf" "Invoice.pdf"')

    assert result.status == DONE and result.verified
    assert (home / "Downloads" / "Invoice.pdf").exists()


def test_a_dry_run_changes_nothing(home: Path) -> None:
    assert ran('trash "~/Downloads/scan.pdf"', dry_run=True).status == DRY
    assert (home / "Downloads" / "scan.pdf").exists()


def test_a_stop_is_heard_before_the_file_is_touched(home: Path) -> None:
    executor = Executor(NoReader(), "direct")
    executor.stop.set()

    assert executor.run(parse_line('trash "~/Downloads/scan.pdf"'), None, "en").status == STOPPED
    assert (home / "Downloads" / "scan.pdf").exists()


def test_the_trash_asks_only_where_the_person_chose_to_be_asked(home: Path) -> None:
    assert ran('trash "~/Downloads/scan.pdf"', DenyAll()).status == REFUSED
    assert (home / "Downloads" / "scan.pdf").exists()

    result = ran('trash "~/Downloads/scan.pdf"', AllowAll())
    assert (result.status, result.risk) == (DONE, "delete")


@pytest.mark.parametrize("line", ['move_file "~/Downloads/scan.pdf" "~/Documents"', 'make_folder "~/Trips"'])
def test_what_loses_nothing_is_never_asked_about(home: Path, line: str) -> None:
    assert ran(line, DenyAll()).status == DONE


def test_a_refusal_is_told_with_its_reason(home: Path) -> None:
    result = ran('rename "~/Downloads/none.pdf" "a.pdf"')

    assert result.status == FAILED and "there is nothing at ~/Downloads/none.pdf" in result.detail


def test_a_line_with_nothing_left_to_do_is_no_failure(home: Path) -> None:
    assert ran('make_folder "~/Documents"').status == NOOP


def test_a_list_has_every_name_with_its_size_and_the_last_changed_first(home: Path) -> None:
    import os
    (home / "Downloads" / "old").mkdir()
    (home / "Downloads" / ".hidden").write_text("")
    for age, name in enumerate(("notes.txt", "scan.pdf", "old")):
        os.utime(home / "Downloads" / name, (1_700_000_000 - age * 86_400,) * 2)

    title, rows = ran('list_folder "~/Downloads"').note[1]

    assert title.startswith("the folder ~/Downloads: 3 files and folders")
    assert [row.split("  ")[:2] for row in rows.splitlines()] == [
        ['"notes.txt"', "10 bytes"], ['"scan.pdf"', "6 bytes"], ['"old"', "folder"]]


def test_a_very_long_list_is_cut_and_says_so(home: Path) -> None:
    for number in range(203):
        (home / "Documents" / f"{number}.txt").write_text("")

    title, rows = ran('list_folder "~/Documents"').note[1]

    assert "203 files and folders" in title and "(200 of them here)" in title
    assert len(rows.splitlines()) == 200


@pytest.mark.parametrize(("path", "why"), [
    ("~/Nothing", "there is no folder"), ("~/Downloads/scan.pdf", "is not a folder"), ("/etc", "own folder"),
])
def test_only_a_folder_of_the_person_is_listed(home: Path, path: str, why: str) -> None:
    result = ran(f'list_folder "{path}"')

    assert result.status == FAILED and why in result.detail
