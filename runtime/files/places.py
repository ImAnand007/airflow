from __future__ import annotations

import os
from dataclasses import dataclass

from .spoken import with_real_folder

HOME = "~"
TRASH = ".Trash"
LIBRARY = "Library"
# What the person keeps in the cloud is theirs, although the system puts it with what belongs to the apps.
CLOUD_FOLDERS = frozenset(("Mobile Documents", "CloudStorage"))

NOT_WHOLE = "give the whole path, from ~/"
OUTSIDE = "only what is in the person's own folder (~) can be worked on by path"
NOT_THEIRS = "that folder belongs to the system and the apps, not to the person's files"


class PathRefused(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    folder: str
    name: str

    @property
    def path(self) -> str:
        """The whole path."""
        return os.path.join(self.folder, self.name)

    @property
    def shown(self) -> str:
        """The path as it is told and written in a line, from the person's folder."""
        return shown(self.path)


def place_of(asked: str) -> Place:
    """The place that a path names, whose folder is the real one it leads to.

    The last name is kept as it is: work on a link is on the link, not on what it leads to.

    Raises:
        PathRefused: The path is not whole, or not one of the person's own files or folders.
    """
    folder, name = os.path.split(os.path.normpath(_whole(asked)))
    place = Place(os.path.realpath(folder), name)
    _check(place.path)

    return place


def folder_at(asked: str) -> str:
    """Where a folder that a path names really is, for what goes into it: the person's own folder too.

    Raises:
        PathRefused: The path is not whole, or it or the link it is leads out of the person's own files.
    """
    path = os.path.realpath(_whole(asked))
    if path != _home():
        _check(path)

    return path


def shown(path: str) -> str:
    """A path as it is told, from the person's folder."""
    home = _home()

    return HOME + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def _whole(asked: str) -> str:
    text = os.path.expanduser(with_real_folder(asked.strip()))
    if not os.path.isabs(text):
        raise PathRefused(NOT_WHOLE)

    return text


def _check(path: str) -> None:
    home = _home()
    if not path.startswith(home + os.sep):
        raise PathRefused(OUTSIDE)

    names = path[len(home) + 1:].split(os.sep)
    if names[0] == LIBRARY and not CLOUD_FOLDERS.intersection(names[1:2]):
        raise PathRefused(NOT_THEIRS)
    if any(name.startswith(".") for name in (names[1:] if names[0] == TRASH else names)):
        raise PathRefused(NOT_THEIRS)


def _home() -> str:
    return os.path.realpath(os.path.expanduser(HOME))
