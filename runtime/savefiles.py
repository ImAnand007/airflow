from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

EXTENSION_SEPARATOR = "."


class FileStore(Protocol):
    def is_folder(self, path: str) -> bool: ...

    def exists(self, path: str) -> bool: ...

    def written_since(self, path: str, started: float) -> bool: ...


class LocalFiles:
    def is_folder(self, path: str) -> bool:
        """Whether a folder is there."""
        return os.path.isdir(path)

    def exists(self, path: str) -> bool:
        """Whether a file is there."""
        return os.path.exists(path)

    def written_since(self, path: str, started: float) -> bool:
        """Whether a file is there and was last written at or after the wall-clock `started`."""
        try:
            return os.path.getmtime(path) >= started
        except OSError:
            return False


@dataclass(frozen=True)
class SaveTarget:
    path: str
    folder: str
    name: str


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


def written_path(files: FileStore, target: SaveTarget, extension: str, started: float) -> str | None:
    """The first path the app wrote since the action began, or None when none was written."""
    for path in paths(target.path, extension):
        if files.written_since(path, started):
            return path

    return None
