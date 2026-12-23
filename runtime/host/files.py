from __future__ import annotations

import errno
import os
import shutil
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Kind(StrEnum):
    FILE = "file"
    FOLDER = "folder"


@dataclass(frozen=True)
class Entry:
    name: str
    kind: Kind
    size_in_bytes: int
    changed_at: float      # wall-clock seconds


class Files(Protocol):
    """The files and folders of the person, by whole path.

    Each method does one thing to one path and raises `OSError` when the system does not let it. None of them asks
    first whether something is in the way: the caller does, and reads the disk again after.
    """

    def kind_of(self, path: str) -> Kind | None:
        """What is at a path, or None for nothing."""

    def is_same(self, path: str, other: str) -> bool:
        """Whether both paths, which are there, are one file: a disk may not tell capital letters apart."""

    def names(self, folder: str) -> list[str]:
        """The names of what is in a folder, written as the disk has them."""

    def entries(self, folder: str) -> list[Entry]:
        """What is in a folder, without what is hidden."""

    def move(self, path: str, destination: str) -> None:
        """Take a file or a folder to a new path."""

    def copy(self, path: str, destination: str) -> None:
        """Copy a file or a whole folder to a new path."""

    def make_folder(self, path: str) -> None:
        """Make a folder, and the ones it goes in."""

    def trash(self, path: str) -> str:
        """Put a file or a folder where the person can take it back from; where it is then."""


class LocalFiles:
    def kind_of(self, path: str) -> Kind | None:
        """What is at a path, a link being what it is and not what it leads to."""
        try:
            os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return None

        return Kind.FOLDER if os.path.isdir(path) else Kind.FILE

    def is_same(self, path: str, other: str) -> bool:
        """Whether both paths are one file."""
        return os.path.samestat(os.lstat(path), os.lstat(other))

    def names(self, folder: str) -> list[str]:
        """The names of what is in a folder."""
        return os.listdir(folder)

    def entries(self, folder: str) -> list[Entry]:
        """What is in a folder, without what is hidden or went away meanwhile."""
        with os.scandir(folder) as found:
            return [entry for each in found if not each.name.startswith(".") and (entry := _entry_of(each)) is not None]

    def move(self, path: str, destination: str) -> None:
        """Take a file or a folder to a new path. Only for another disk is it copied and then taken away here.

        Any other refusal of the system stands: a copy would get around it, and erase what it protects.
        """
        try:
            self._rename(path, destination)
        except OSError as refused:
            if refused.errno != errno.EXDEV:
                raise

            shutil.move(path, destination)

    def _rename(self, path: str, destination: str) -> None:
        os.rename(path, destination)

    def copy(self, path: str, destination: str) -> None:
        """Copy a file or a whole folder, its links as links."""
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.copytree(path, destination, symlinks=True)
        else:
            shutil.copy2(path, destination, follow_symlinks=False)

    def make_folder(self, path: str) -> None:
        """Make a folder, and the ones it goes in."""
        os.makedirs(path)

    def trash(self, path: str) -> str:
        """No common place to take files back from is known here."""
        raise OSError("there is no trash on this system")


def _entry_of(found: os.DirEntry[str]) -> Entry | None:
    try:
        stat, is_folder = found.stat(follow_symlinks=False), found.is_dir()
    except FileNotFoundError:
        return None

    return Entry(found.name, Kind.FOLDER if is_folder else Kind.FILE, stat.st_size, stat.st_mtime)
