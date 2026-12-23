from __future__ import annotations

import os
from typing import Protocol

from .files import Kind, LocalFiles


class FileManager(Protocol):
    def copyItemAtPath_toPath_error_(self, path: str, destination: str, error: None) -> tuple[bool, object]: ...

    def trashItemAtURL_resultingItemURL_error_(self, url: object, resulting: None,
                                               error: None) -> tuple[bool, object, object]: ...


class Workspace(Protocol):
    def isFilePackageAtPath_(self, path: str) -> bool: ...


class MacFiles(LocalFiles):
    def __init__(self, manager: FileManager | None = None, workspace: Workspace | None = None) -> None:
        self._manager, self._workspace = manager, workspace

    def kind_of(self, path: str) -> Kind | None:
        """What is at a path: a document or an app that is a folder underneath is the one file that the person sees."""
        kind = super().kind_of(path)
        is_file = kind is Kind.FOLDER and bool(os.path.splitext(path)[1]) and self._shows_one_file(path)

        return Kind.FILE if is_file else kind

    def copy(self, path: str, destination: str) -> None:
        """Copy as the system does, with the tags and the other attributes of a file."""
        is_done, error = self._system().copyItemAtPath_toPath_error_(path, destination, None)
        if not is_done:
            raise OSError(_said(error))

    def trash(self, path: str) -> str:
        """Put a file or a folder in the Trash, and say where it is there."""
        from Foundation import NSURL

        is_done, resulting, error = self._system().trashItemAtURL_resultingItemURL_error_(
            NSURL.fileURLWithPath_(path), None, None)
        if not is_done:
            raise OSError(_said(error))

        return str(resulting.path()) if resulting is not None else ""

    def _shows_one_file(self, path: str) -> bool:
        if self._workspace is None:
            from AppKit import NSWorkspace

            self._workspace = NSWorkspace.sharedWorkspace()

        return bool(self._workspace.isFilePackageAtPath_(path))

    def _system(self) -> FileManager:
        if self._manager is None:
            from Foundation import NSFileManager

            self._manager = NSFileManager.defaultManager()

        return self._manager


def _said(error: object) -> str:
    describe = getattr(error, "localizedDescription", None)

    return str(describe()) if callable(describe) else "the system did not say why"
