from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from . import axtree, savedialog, savechecks, savefiles, savemenu
from .actions import Action
from .result import DONE, FAILED, Result, STOPPED
from .savefiles import (FileStore as FileStore, LocalFiles as LocalFiles, SaveTarget as SaveTarget,
                        appended_extension, paths, written_path)
from .savewords import FALLBACK_LANGUAGE as FALLBACK_LANGUAGE, message as message
from .savewords import panel_failure as panel_failure
from .snapshot import Element, Snapshot

GO_TO_FOLDER_SHORTCUT = "cmd+shift+g"
CONFIRM_KEY = "enter"
SELECT_ALL_KEY = "cmd+a"
CANCEL_KEY = "escape"
PANEL_WAIT_IN_SECONDS = 4.0
POLL_IN_SECONDS = 0.1
NAME_FIELD_IDENTIFIER = "saveAsNameTextField"
DOCUMENT_ATTRIBUTE = "AXDocument"


class Actuator(Protocol):
    reader: object
    stop: object

    def _press(self, combo: str) -> bool: ...

    def _type_text(self, text: str) -> bool: ...


def save(actuator: Actuator, action: Action, language: str) -> Result:
    """Save the document in front to the action's path through the app's save panel."""
    panel = SavePanel(actuator.reader, actuator._press, actuator._type_text, actuator.stop.is_set, language)

    return panel.save(action)


@dataclass
class SavePanel:
    reader: object
    press: Callable[[str], bool]
    type_text: Callable[[str], bool]
    should_stop: Callable[[], bool]
    language: str = FALLBACK_LANGUAGE
    files: FileStore = field(default_factory=LocalFiles)
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time
    wall_clock: Callable[[], float] = time.time
    _opened: bool = field(default=False, init=False, compare=False)
    _field_handle: object = field(default=None, init=False, compare=False)

    def save(self, action: Action) -> Result:
        """Save the document in front to the action's path through the app's save panel."""
        target = savefiles.target(self.files, action.text or "")
        if isinstance(target, str):
            return self._fail(action, target)
        started = self.wall_clock()
        if self.should_stop():
            return Result(STOPPED, action.line())
        screen = axtree.capture(self.reader, menus=True)
        window = self._window(screen)
        if window is None:
            return self._fail(action, "no_document")
        own_file = savefiles.own_file(self._attribute(window, DOCUMENT_ATTRIBUTE), target)
        if own_file is not None and not screen.dialog:
            return self._save_in_place(action, own_file, started)
        panel = self._panel(action, screen)
        if isinstance(panel, Result):
            return panel
        field = self._name_field(panel)
        if field is None:
            return self._fail_panel(action, "no_name_field")
        self._field_handle = field.handle
        for reason in (self._go_to_folder(field, target.folder), self._set_name(field, target.name)):
            if reason is not None:
                return self._fail_panel(action, reason)

        return self._confirm(action, target, started)

    def _save_in_place(self, action: Action, document: str, started: float) -> Result:
        """Write the document over its own file with the plain save shortcut, no panel."""
        if self.should_stop() or not self.press(savemenu.SAVE_SHORTCUT):
            return self._fail(action, "no_panel")
        self._opened = True
        path = self._await_written([document], started)
        if path is None:
            return self._fail_panel(action, "not_written")

        return Result(DONE, action.line(), path)

    def _panel(self, action: Action, screen: Snapshot) -> Snapshot | Result:
        """The panel to fill: the one already open in the window, or the one a save command opens."""
        if screen.dialog:
            if self._name_field(screen) is None:
                return self._fail(action, "dialog_open")
            return screen
        reason = self._open(action, screen)
        if reason is not None:
            return reason
        panel = self._wait_until(lambda snapshot: bool(snapshot.dialog))
        if panel is None:
            return self._fail(action, "no_panel")

        return panel

    def _open(self, action: Action, screen: Snapshot) -> Result | None:
        """Open the save panel: the plain save when the document has no file, else the save-as entry."""
        document = self._attribute(self._window(screen), DOCUMENT_ATTRIBUTE)
        # An AXDocument the app does not answer is not proof of an untitled document: the save-as
        # entry is used for it, so a document with a file is never written over in place.
        if isinstance(document, str) and not document.strip():
            return self._open_panel(action, lambda: self.press(savemenu.SAVE_SHORTCUT))
        entry = savemenu.save_entry(screen.elements)
        if entry is not None:
            return self._open_panel(action, lambda: savemenu.press(self.reader.ax, entry.handle))
        shortcut = savemenu.derived_save_as_shortcut(screen.elements)
        if shortcut is None:
            return self._fail(action, "no_save_as")

        return self._open_panel(action, lambda: self.press(shortcut))

    def _open_panel(self, action: Action, opener: Callable[[], bool]) -> Result | None:
        """Open the panel with a save command, marking it as this action's own."""
        if self.should_stop() or not opener():
            return self._fail(action, "no_panel")
        self._opened = True

        return None

    def _go_to_folder(self, field: Element, folder: str) -> str | None:
        reason = self._key(GO_TO_FOLDER_SHORTCUT)
        if reason is not None:
            return reason
        if self._wait_until(self._folder_field_ready) is None:
            return "focus_lost"
        reason = self._type(folder)
        if reason is not None:
            return reason
        reason = self._key(CONFIRM_KEY)
        if reason is not None:
            return reason
        if self._wait_until(savechecks.field_is_focused(field, wished=True)) is None:
            return "focus_lost"

        return None

    def _folder_field_ready(self, snapshot: Snapshot) -> bool:
        """Whether a sheet the save panel opened for the folder now holds the keyboard in a field."""
        return savedialog.folder_field(self.reader, snapshot, self._field_handle) is not None

    def _set_name(self, field: Element, name: str) -> str | None:
        if self._wait_until(savechecks.field_is_focused(field, wished=True)) is None:
            return "focus_lost"
        reason = self._key(SELECT_ALL_KEY, field.handle)
        if reason is not None:
            return reason

        return self._type(name, field.handle)

    def _confirm(self, action: Action, target: SaveTarget, started: float) -> Result:
        panel = self._panel_snapshot()
        shown = savechecks.field_value(self.reader, panel, self._field_handle) if panel is not None else None
        reason = savechecks.refusal(panel, shown, target)
        if reason is not None:
            return self._fail_panel(action, reason)
        extension = appended_extension(shown, target.name)
        reason = self._key(CONFIRM_KEY, self._field_handle)
        if reason is not None:
            return self._fail_panel(action, reason)
        closed = self._wait_until(self._panel_closed) is not None
        replaced = False
        if not closed and self._answer_replace(target):
            replaced = True
            closed = self._wait_until(self._panel_closed) is not None
        if not closed:
            return self._fail_panel(action, "panel_stuck")
        path = self._await_written(paths(target.path, extension), started)
        if path is None:
            return self._fail_panel(action, "not_written")

        return Result(DONE, action.line(), f"replaced {path}" if replaced else path)

    def _await_written(self, candidates: Sequence[str], started: float) -> str | None:
        deadline = self.now() + PANEL_WAIT_IN_SECONDS
        path = written_path(self.files, candidates, started)
        while path is None and not self.should_stop() and self.now() < deadline:
            self.sleep(POLL_IN_SECONDS)
            path = written_path(self.files, candidates, started)

        return path

    def _answer_replace(self, target: SaveTarget) -> bool:
        """Answer the replace prompt of the file the request named: only while the save panel is
        gone and the prompt names that file."""
        if self.should_stop() or not self.files.exists(target.path):
            return False
        prompt = savedialog.dialog(self.reader, self.should_stop)
        if prompt is None:
            return False
        if self._holds_the_panel(prompt) or not savechecks.names_file(prompt, target.name):
            return False

        return self.press(CONFIRM_KEY)

    def _cancel_panel(self) -> bool:
        """Close the panel this action opened, by its cancel button or escape, and say whether it went."""
        self._close_sheets_over_the_panel()
        snapshot = savedialog.dialog(self.reader, self.should_stop)
        handle = savechecks.cancel_button(snapshot) if snapshot is not None else None
        if snapshot is not None and (handle is None or not savemenu.press(self.reader.ax, handle)):
            self.press(CANCEL_KEY)

        return self._wait_until(self._panel_closed) is not None

    def _close_sheets_over_the_panel(self) -> None:
        """Close any sheet the panel this action opened put over it, so its own cancel can be pressed."""
        for _ in range(savedialog.DIALOG_DEPTH_LIMIT):
            snapshot = savedialog.dialog(self.reader, self.should_stop)
            if savedialog.folder_field(self.reader, snapshot, self._field_handle) is None:
                return
            handle = savedialog.close_button(snapshot)
            if handle is None or not savemenu.press(self.reader.ax, handle):
                self.press(CANCEL_KEY)

    def _key(self, combo: str, handle: object = None) -> str | None:
        if self._focused_field(handle) is None or not self.press(combo):
            return "focus_lost"

        return None

    def _type(self, text: str, handle: object = None) -> str | None:
        if self._focused_field(handle) is None or not self.type_text(text):
            return "focus_lost"

        return None

    @staticmethod
    def _panel_closed(snapshot: Snapshot) -> bool:
        return not snapshot.dialog

    def _panel_snapshot(self) -> Snapshot | None:
        """The panel as it is now, or None when it is gone, it is not the panel this action filled,
        or the stop was asked for."""
        snapshot = savedialog.dialog(self.reader, self.should_stop)
        if snapshot is None or not self._holds_the_panel(snapshot):
            return None

        return snapshot

    def _holds_the_panel(self, snapshot: Snapshot) -> bool:
        """Whether a snapshot still holds the name field of the panel this action filled."""
        return savechecks.holds(snapshot, self._field_handle)

    def _focused_field(self, handle: object = None) -> Element | None:
        """The focused field of the panel this action filled, or of a sheet it opened, only while
        the keyboard is in it and it is not protected."""
        dialog = savedialog.dialog(self.reader, self.should_stop)
        return savedialog.focused_field(self.reader, dialog, self._field_handle, handle)

    def _name_field(self, snapshot: Snapshot | None) -> Element | None:
        """The panel's name field: the focused field the panel names as its own, else the focused one."""
        return savedialog.name_field(self.reader, snapshot, NAME_FIELD_IDENTIFIER)

    @staticmethod
    def _window(screen: Snapshot) -> object | None:
        return screen.binding.window if screen.binding is not None else None

    def _attribute(self, handle: object, name: str) -> object:
        return savedialog.attribute(self.reader, handle, name)

    def _fail(self, action: Action, name: str) -> Result:
        if self.should_stop():
            return Result(STOPPED, action.line())

        return Result(FAILED, action.line(), message(self.language, name))

    def _fail_panel(self, action: Action, name: str) -> Result:
        """Fail after a panel appeared: close the one this action opened and say whether it went."""
        if self.should_stop():
            return Result(STOPPED, action.line())
        if not self._opened:
            return self._fail(action, name)
        state = message(self.language, "closed" if self._cancel_panel() else "open")

        return Result(FAILED, action.line(), f"{message(self.language, name)} ({state})")

    def _wait_until(self, arrived: Callable[[Snapshot], bool]) -> Snapshot | None:
        deadline = self.now() + PANEL_WAIT_IN_SECONDS
        while not self.should_stop() and self.now() < deadline:
            snapshot = axtree.capture(self.reader, menus=False)
            if arrived(snapshot):
                return snapshot
            self.sleep(POLL_IN_SECONDS)

        return None
