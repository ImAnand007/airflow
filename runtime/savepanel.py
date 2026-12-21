from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from . import axtree
from .actions import Action
from .result import DONE, FAILED, Result, STOPPED
from .snapshot import Element, Snapshot

SAVE_SHORTCUT = "cmd+s"
GO_TO_FOLDER_SHORTCUT = "cmd+shift+g"
CONFIRM_KEY = "enter"
SELECT_ALL_KEY = "cmd+a"
PANEL_WAIT_IN_SECONDS = 4.0
POLL_IN_SECONDS = 0.1
TEXT_FIELD_ROLES = ("AXTextField", "AXSearchField", "AXComboBox")
OUTSIDE_HOME = "only folders in the home folder, or /Applications"
NO_DOCUMENT = "there is no document to save"
DIALOG_OPEN = "a dialog is open in this window: it has to be answered or closed first"
NO_NAME = "no file name was given"
NO_FOLDER = "the folder does not exist"
FILE_EXISTS = "the file exists"
NO_PANEL = "the save panel did not appear"
NO_NAME_FIELD = "the save panel has no name field"
PANEL_STUCK = "the save panel did not close"
NOT_WRITTEN = "the file was not written"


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
        """Whether the file is there and was last written at or after `started`."""
        try:
            return os.path.getmtime(path) >= started
        except OSError:
            return False


@dataclass(frozen=True)
class SaveTarget:
    path: str
    folder: str
    name: str


@dataclass(frozen=True)
class SavePanel:
    reader: object
    press: Callable[[str], bool]
    type_text: Callable[[str], bool]
    should_stop: Callable[[], bool]
    files: FileStore = field(default_factory=LocalFiles)
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.monotonic

    def save(self, action: Action, snapshot: Snapshot | None = None) -> Result:
        """Save the document in front to the action's path through the system's save panel."""
        target = self._target(action)
        if isinstance(target, Result):
            return target
        if snapshot is not None and (snapshot.dialog or not snapshot.elements):
            detail = DIALOG_OPEN if snapshot.dialog else NO_DOCUMENT
            return Result(FAILED, action.line(), detail)
        started = self.now()
        if not self.press(SAVE_SHORTCUT):
            return self._fail(action, NO_PANEL)
        panel = self._wait_until(lambda snapshot: bool(snapshot.dialog))
        if panel is None:
            return self._fail(action, NO_PANEL)
        name_field = self._name_field(panel)
        if name_field is None:
            return Result(FAILED, action.line(), NO_NAME_FIELD)
        if not self._go_to_folder(target.folder, name_field):
            return self._fail(action, NO_FOLDER)
        if not self._set_name(target.name, name_field):
            return self._fail(action, NOT_WRITTEN)

        return self._confirm(action, target, started)

    def _target(self, action: Action) -> SaveTarget | Result:
        raw = (action.text or "").strip()
        if not raw:
            return Result(FAILED, action.line(), NO_NAME)
        path = os.path.realpath(os.path.expanduser(raw))
        home = os.path.realpath(os.path.expanduser("~"))
        if not path.startswith(home + os.sep):
            return Result(FAILED, action.line(), OUTSIDE_HOME)
        folder, name = os.path.split(path)
        if not name:
            return Result(FAILED, action.line(), NO_NAME)
        if not self.files.is_folder(folder):
            return Result(FAILED, action.line(), NO_FOLDER)
        if self.files.exists(path):
            return Result(FAILED, action.line(), FILE_EXISTS)

        return SaveTarget(path, folder, name)

    def _fail(self, action: Action, detail: str) -> Result:
        if self.should_stop():
            return Result(STOPPED, action.line())

        return Result(FAILED, action.line(), detail)

    def _go_to_folder(self, folder: str, name_field: Element) -> bool:
        if not self.press(GO_TO_FOLDER_SHORTCUT):
            return False
        if self._wait_for_field(name_field.handle, matches=False) is None:
            return False
        if not self.type_text(folder):
            return False
        if not self.press(CONFIRM_KEY):
            return False

        return self._wait_for_field(name_field.handle, matches=True) is not None

    def _set_name(self, name: str, name_field: Element) -> bool:
        self._focus(name_field)
        if name_field.value:
            self.press(SELECT_ALL_KEY)

        return self.type_text(name)

    def _focus(self, element: Element) -> None:
        if element.handle is None:
            return
        self.reader.ax.set_attr(element.handle, "AXFocused", True)

    def _confirm(self, action: Action, target: SaveTarget, started: float) -> Result:
        if not self.press(CONFIRM_KEY):
            return self._fail(action, PANEL_STUCK)
        if self._wait_until(lambda snapshot: not snapshot.dialog) is None:
            detail = FILE_EXISTS if self.files.exists(target.path) else PANEL_STUCK
            return self._fail(action, detail)
        if not self.files.written_since(target.path, started):
            return self._fail(action, NOT_WRITTEN)

        return Result(DONE, action.line(), target.path)

    def _wait_for_field(self, handle: object, matches: bool) -> Element | None:
        def arrived(snapshot: Snapshot) -> bool:
            field = self._focused_field_of(snapshot)
            if field is None:
                return False

            return field.handle == handle if matches else field.handle != handle

        return self._focused_field_of(self._wait_until(arrived))

    def _wait_until(self, arrived: Callable[[Snapshot], bool]) -> Snapshot | None:
        deadline = self.now() + PANEL_WAIT_IN_SECONDS
        while not self.should_stop() and self.now() < deadline:
            snapshot = axtree.capture(self.reader, menus=False)
            if arrived(snapshot):
                return snapshot
            self.sleep(POLL_IN_SECONDS)

        return None

    def _name_field(self, snapshot: Snapshot) -> Element | None:
        focused = self._focused_field_of(snapshot)
        if focused is not None:
            return focused
        fields = [element for element in snapshot.elements if element.role in TEXT_FIELD_ROLES and element.enabled]

        return fields[0] if len(fields) == 1 else None

    @staticmethod
    def _focused_field_of(snapshot: Snapshot | None) -> Element | None:
        for element in snapshot.elements if snapshot is not None else ():
            if element.focused and element.role in TEXT_FIELD_ROLES:
                return element

        return None
