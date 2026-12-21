from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

EXTENSION_SEPARATOR = "."
HOME = "~"
DEFAULT_FOLDER = os.path.join(HOME, "Documents")


class FileStore(Protocol):
    def is_folder(self, path: str) -> bool: ...

    def exists(self, path: str) -> bool: ...

    def written_since(self, path: str, started: float) -> bool: ...

    def extended(self, path: str) -> list[str]: ...


class LocalFiles:
    def is_folder(self, path: str) -> bool:
        """Whether a folder is there."""
        return os.path.isdir(path)

    def exists(self, path: str) -> bool:
        """Whether a document is there."""
        return holds_document(path)

    def written_since(self, path: str, started: float) -> bool:
        """Whether a file is there and was last written at or after the wall-clock `started`."""
        try:
            return os.path.getmtime(path) >= started
        except OSError:
            return False

    def extended(self, path: str) -> list[str]:
        """The files there named like this one with one more extension, which an app may add without showing it."""
        folder, name = os.path.split(path)
        try:
            return [os.path.join(folder, found) for found in sorted(os.listdir(folder))
                    if appended_extension(found, name)[1:].isalnum()]
        except OSError:
            return []


@dataclass(frozen=True)
class SaveTarget:
    path: str
    folder: str
    name: str


def holds_document(path: str) -> bool:
    """Whether a save would replace something: a document may be a folder with an extension, a plain folder is not one."""
    return os.path.exists(path) and not (os.path.isdir(path) and not os.path.splitext(path)[1])


def resolved(asked: str) -> str:
    """The whole path of a file to save: a name with no folder of its own goes with the user's documents."""
    return os.path.realpath(os.path.join(os.path.expanduser(DEFAULT_FOLDER), os.path.expanduser(asked.strip())))


def target(files: FileStore, asked: str) -> SaveTarget | str:
    """The path a request names as a save target, or the name of the reason it is not one."""
    text = (asked or "").strip()
    if not text:
        return "no_name"
    path = resolved(text)
    home = os.path.realpath(os.path.expanduser(HOME))
    if not path.startswith(home + os.sep):
        return "outside_home"
    folder, name = os.path.split(path)
    if not name:
        return "no_name"
    if not files.is_folder(folder):
        return "no_folder"

    return SaveTarget(path, folder, name)


def own_file(document: object, target: SaveTarget) -> str | None:
    """The document's own file when it is the file the request named, its extension aside."""
    if not isinstance(document, str) or not document.strip():
        return None
    path = document.strip()
    if path == target.path or appended_extension(path, target.path):
        return path

    return None


def appended_extension(shown: str, name: str) -> str:
    """The one extension the panel appended to the name, or "" when it kept the name as asked."""
    text = shown.strip()
    if not text.startswith(name + EXTENSION_SEPARATOR):
        return ""
    suffix = text[len(name):]

    return suffix if suffix.count(EXTENSION_SEPARATOR) == 1 else ""


def paths(path: str, extension: str) -> list[str]:
    """The path the request named, and the one the app's own extension makes of it."""
    return [path] if not extension else [path, path + extension]


def written_path(files: FileStore, candidates: Sequence[str], started: float) -> str | None:
    """The first of the paths the app wrote since the action began, or None when none was."""
    for path in (*candidates, *files.extended(candidates[0])):
        if files.written_since(path, started):
            return path

    return None
