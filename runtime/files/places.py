from __future__ import annotations

import os
from dataclasses import dataclass

from .spoken import with_real_folder

HOME = "~"
# Written folded, as they are compared: the disk does not tell capital letters apart.
TRASH = ".trash"
LIBRARY = "library"
# What the person keeps in the cloud is theirs, although the system puts it with what belongs to the apps.
CLOUD_FOLDERS = frozenset(("mobile documents", "cloudstorage"))
NAMES_TO_A_CLOUD_ROOT = 3      # Library, one of those, and the account or the app it is of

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
    if _is_kept_by_the_system(_names(place.path)):
        raise PathRefused(NOT_THEIRS)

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


def is_in_a_trash(asked: str) -> bool:
    """Whether a path is of something that was put in the trash."""
    return TRASH in asked.casefold().split(os.sep)[:-1]


def _whole(asked: str) -> str:
    text = os.path.expanduser(with_real_folder(asked.strip()))
    if not os.path.isabs(text):
        raise PathRefused(NOT_WHOLE)

    return text


def _check(path: str) -> None:
    if not path.startswith(_home() + os.sep):
        raise PathRefused(OUTSIDE)

    names = _names(path)
    if names[0] == LIBRARY and not CLOUD_FOLDERS.intersection(names[1:2]):
        raise PathRefused(NOT_THEIRS)
    if any(name.startswith(".") and name != TRASH for name in names):
        raise PathRefused(NOT_THEIRS)


def _names(path: str) -> list[str]:
    """The folders of a path under the person's, and its name, folded."""
    return path[len(_home()) + 1:].casefold().split(os.sep)


def _is_kept_by_the_system(names: list[str]) -> bool:
    """Whether a folder is only a way to the person's files: a trash, and the root of each cloud account."""
    return names[-1] == TRASH or (names[0] == LIBRARY and len(names) <= NAMES_TO_A_CLOUD_ROOT)


def _home() -> str:
    return os.path.realpath(os.path.expanduser(HOME))
