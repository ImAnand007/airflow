from __future__ import annotations

import errno
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime.host.files import LocalFiles

needs_permissions = pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                                       reason="nothing is refused here")


class TwoDisks(LocalFiles):
    """A destination that is on another disk, where nothing can be renamed to."""

    def _rename(self, path: str, destination: str) -> None:
        raise OSError(errno.EXDEV, "Cross-device link")


@pytest.fixture
def closed(tmp_path: Path) -> Iterator[Path]:
    """A folder whose names the system does not let anyone change, with a file in it."""
    folder = tmp_path / "closed"
    folder.mkdir()
    (folder / "scan.pdf").write_text("a scan")
    folder.chmod(0o555)
    yield folder
    folder.chmod(0o755)


@needs_permissions
def test_a_refused_move_leaves_the_file_and_no_copy_of_it(closed: Path, tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        LocalFiles().move(str(closed / "scan.pdf"), str(tmp_path / "scan.pdf"))

    assert (closed / "scan.pdf").read_text() == "a scan" and not (tmp_path / "scan.pdf").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS protects the folders of a person this way")
def test_a_folder_that_macos_protects_is_not_copied_and_erased(tmp_path: Path) -> None:
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "scan.pdf").write_text("a scan")
    subprocess.run(["/bin/chmod", "+a", "everyone deny delete", str(downloads)], check=True)

    with pytest.raises(PermissionError):
        LocalFiles().move(str(downloads), str(tmp_path / "Other"))
    subprocess.run(["/bin/chmod", "-N", str(downloads)], check=True)

    assert (downloads / "scan.pdf").read_text() == "a scan" and not (tmp_path / "Other").exists()


def test_a_file_still_goes_to_another_disk(tmp_path: Path) -> None:
    (tmp_path / "scan.pdf").write_text("a scan")

    TwoDisks().move(str(tmp_path / "scan.pdf"), str(tmp_path / "other.pdf"))

    assert (tmp_path / "other.pdf").read_text() == "a scan" and not (tmp_path / "scan.pdf").exists()
