from __future__ import annotations

from pathlib import Path

from tests.files.disk import ClosedTrash, GuardedTrash
from tests.files.test_work import did, refusal, undone


def test_a_file_comes_back_from_a_trash_that_cannot_be_listed(home: Path) -> None:
    disk = GuardedTrash(home)
    (home / ".Trash" / "scan.pdf").write_text("an older one")

    undone(disk, did(disk, 'trash "~/Downloads/scan.pdf"'))

    assert (home / "Downloads" / "scan.pdf").read_text() == "a scan"


def test_a_trash_that_is_closed_to_airflow_names_the_access_it_needs(home: Path) -> None:
    disk = ClosedTrash(home)
    done = did(disk, 'trash "~/Downloads/scan.pdf"')

    assert "Full Disk Access" in refusal(disk, done.undo[0])
