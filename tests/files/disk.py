from __future__ import annotations

import os
from pathlib import Path

from runtime.host.files import LocalFiles


class FakeTrash(LocalFiles):
    """A real folder of a test as the disk, with a trash of its own that renames what has a name it already holds."""

    def __init__(self, home: Path) -> None:
        self.folder = home / ".Trash"
        self.folder.mkdir()

    def trash(self, path: str) -> str:
        """Put it in the trash of the test."""
        stem, extension = os.path.splitext(os.path.basename(path))
        place, number = self.folder / f"{stem}{extension}", 2
        while place.exists():
            place, number = self.folder / f"{stem} {number}{extension}", number + 1
        os.rename(path, place)

        return str(place)


class GuardedTrash(FakeTrash):
    """A trash that macOS lets no one list, though what is in it may be found and taken out by its path."""

    def names(self, folder: str) -> list[str]:
        """Refuse for the trash as macOS does."""
        if folder == str(self.folder):
            raise PermissionError(1, "Operation not permitted")

        return super().names(folder)


class ClosedTrash(GuardedTrash):
    """A trash that macOS lets nothing be taken out of."""

    def move(self, path: str, destination: str) -> None:
        """Refuse for the trash as macOS does."""
        if path.startswith(str(self.folder)):
            raise PermissionError(1, "Operation not permitted")
        super().move(path, destination)


class DeafDisk(FakeTrash):
    """A disk that says yes and does nothing."""

    def move(self, path: str, destination: str) -> None:
        """Do nothing."""

    def copy(self, path: str, destination: str) -> None:
        """Do nothing."""

    def make_folder(self, path: str) -> None:
        """Do nothing."""

    def trash(self, path: str) -> str:
        """Do nothing."""
        return path


class ClosedDisk(FakeTrash):
    """A disk whose folders the person did not open to Airflow."""

    def move(self, path: str, destination: str) -> None:
        """Refuse as macOS does."""
        raise PermissionError(1, "Operation not permitted")

    def entries(self, folder: str) -> list:
        """Refuse as macOS does."""
        raise PermissionError(1, "Operation not permitted")
