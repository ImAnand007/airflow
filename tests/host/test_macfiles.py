from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.host.files import Kind
from runtime.host.macfiles import MacFiles


class FakeManager:
    """The file manager of the system, answering what it is told to."""

    def __init__(self, resulting: str | None = None, error: str | None = None) -> None:
        self.asked: list[str] = []
        self.resulting, self.error = resulting, error

    def _failure(self) -> object:
        return None if self.error is None else SimpleNamespace(localizedDescription=lambda: self.error)

    def copyItemAtPath_toPath_error_(self, path: str, destination: str, error: None) -> tuple[bool, object]:
        """Note what is copied."""
        self.asked += [path, destination]

        return self.error is None, self._failure()

    def trashItemAtURL_resultingItemURL_error_(self, url: object, resulting: None,
                                               error: None) -> tuple[bool, object, object]:
        """Note what goes to the trash."""
        self.asked.append(str(url.path()))
        now = None if self.resulting is None else SimpleNamespace(path=lambda: self.resulting)

        return self.error is None, now, self._failure()


def test_the_trash_says_where_a_file_is_then() -> None:
    pytest.importorskip("Foundation")
    manager = FakeManager(resulting="/Users/ana/.Trash/a 2.pdf")

    assert MacFiles(manager).trash("/Users/ana/a.pdf") == "/Users/ana/.Trash/a 2.pdf"
    assert manager.asked == ["/Users/ana/a.pdf"]


def test_what_the_system_refuses_is_raised_with_its_words() -> None:
    with pytest.raises(OSError, match="no room"):
        MacFiles(FakeManager(error="no room")).copy("/a", "/b")


def test_the_system_copies_a_whole_folder_and_never_over_another(tmp_path: Path) -> None:
    pytest.importorskip("Foundation")
    (tmp_path / "trip").mkdir()
    (tmp_path / "trip" / "a.txt").write_text("words")

    files = MacFiles()
    files.copy(str(tmp_path / "trip"), str(tmp_path / "trip 2"))

    assert (tmp_path / "trip 2" / "a.txt").read_text() == "words"
    assert files.kind_of(str(tmp_path / "trip 2")) is Kind.FOLDER
    with pytest.raises(OSError):
        files.copy(str(tmp_path / "trip"), str(tmp_path / "trip 2"))


class Packages:
    """A workspace that knows one kind of document kept as a folder."""

    def isFilePackageAtPath_(self, path: str) -> bool:
        """Whether it is of that kind."""
        return path.endswith(".pages")


def test_a_document_kept_as_a_folder_is_one_file(tmp_path: Path) -> None:
    for name in ("Letter.pages", "Letters", "project.old"):
        (tmp_path / name).mkdir()
    files = MacFiles(FakeManager(), Packages())

    kinds = [files.kind_of(str(tmp_path / name)) for name in ("Letter.pages", "Letters", "project.old", "none.pages")]

    assert kinds == [Kind.FILE, Kind.FOLDER, Kind.FOLDER, None]


def test_macos_says_which_folders_are_one_file(tmp_path: Path) -> None:
    pytest.importorskip("AppKit")
    for name in ("Thing.app", "project.old"):
        (tmp_path / name).mkdir()

    kinds = [MacFiles().kind_of(str(tmp_path / name)) for name in ("Thing.app", "project.old")]

    assert kinds == [Kind.FILE, Kind.FOLDER]
