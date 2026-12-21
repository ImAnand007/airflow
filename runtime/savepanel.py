from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from . import axtree, savechecks, savefiles, savemenu
from .actions import Action
from .result import DONE, FAILED, Result, STOPPED
from .savefiles import (FileStore as FileStore, LocalFiles as LocalFiles, SaveTarget as SaveTarget,
                        appended_extension, paths, written_path)
from .savewords import FALLBACK_LANGUAGE as FALLBACK_LANGUAGE, message as message
from .snapshot import Element, Snapshot

GO_TO_FOLDER_SHORTCUT = "cmd+shift+g"
CONFIRM_KEY = "enter"
SELECT_ALL_KEY = "cmd+a"
PANEL_WAIT_IN_SECONDS = 4.0
POLL_IN_SECONDS = 0.1
NAME_FIELD_IDENTIFIER = "saveAsNameTextField"
CANCEL_SUBROLE = "AXCancelButton"
DOCUMENT_ATTRIBUTE = "AXDocument"
NAME_ATTRIBUTE = "AXValue"
IDENTIFIER_ATTRIBUTE = "AXIdentifier"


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
    _opened: bool = field(default=False, init=False, compare=False)
    _field_handle: object = field(default=None, init=False, compare=False)

    def save(self, action: Action) -> Result:
        """Save the document in front to the action's path through the app's save panel."""
        target = savefiles.target(self.files, action.text or "")
        if isinstance(target, str):
            return self._fail(action, target)
        started = self.now()
        if self.should_stop():
            return Result(STOPPED, action.line())
        screen = axtree.capture(self.reader, menus=True)
        if self._window(screen) is None:
            return self._fail(action, "no_document")
        panel = self._panel(action, screen)
        if isinstance(panel, Result):
            return panel
        field = self._name_field(panel)
        if field is None:
            return self._fail(action, "no_name_field")
        self._field_handle = field.handle
        for reason in (self._go_to_folder(field, target.folder), self._set_name(field, target.name)):
            if reason is not None:
                return self._fail(action, reason)

        return self._confirm(action, target, started)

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
            if self.should_stop() or not self.press(savemenu.SAVE_SHORTCUT):
                return self._fail(action, "no_panel")
            self._opened = True
            return None
        entry = savemenu.save_entry(screen.elements)
        if entry is None:
            return self._fail(action, "no_save_as")
        if self.should_stop():
            return self._fail(action, "no_panel")
        self._opened = True
        if not savemenu.press(self.reader.ax, entry.handle):
            return self._fail(action, "no_panel")

        return None

    def _go_to_folder(self, field: Element, folder: str) -> str | None:
        reason = self._key(GO_TO_FOLDER_SHORTCUT)
        if reason is not None:
            return reason
        if self._wait_until(self._field_is(field, wished=False)) is None:
            return "focus_lost"
        reason = self._type(folder)
        if reason is not None:
            return reason

        return self._key(CONFIRM_KEY)

    def _set_name(self, field: Element, name: str) -> str | None:
        if self._wait_until(self._field_is(field, wished=True)) is None:
            return "focus_lost"
        reason = self._key(SELECT_ALL_KEY, field.handle)
        if reason is not None:
            return reason

        return self._type(name, field.handle)

    def _confirm(self, action: Action, target: SaveTarget, started: float) -> Result:
        panel = self._panel_snapshot()
        shown = self._field_text(panel, self._field_handle) if panel is not None else None
        reason = savechecks.refusal(panel, shown, target)
        if reason is not None:
            return self._fail(action, reason)
        extension = appended_extension(shown, target.name)
        reason = self._key(CONFIRM_KEY, self._field_handle)
        if reason is not None:
            return self._fail(action, reason)
        closed = self._wait_until(self._panel_closed) is not None
        replaced = False
        if not closed and self._answer_replace(target):
            replaced = True
            closed = self._wait_until(self._panel_closed) is not None
        if not closed:
            self._cancel_panel(target)
            return self._fail(action, "panel_stuck")
        path = written_path(self.files, paths(target.path, extension), started)
        if path is None:
            return self._fail(action, "not_written")

        return Result(DONE, action.line(), f"replaced {path}" if replaced else path)

    def _field_text(self, panel: Snapshot, handle: object) -> str | None:
        """The whole name the panel's own field holds, or None when the panel no longer has it.
        A snapshot cuts a long value at the host's limit, so a cut one is read whole."""
        field = next((field for field in panel.elements if field.handle == handle), None)
        if field is None:
            return None
        if len(field.value) < axtree.VALUE_LIMIT:
            return field.value
        try:
            whole = self.reader.ax.attr_raw(handle, NAME_ATTRIBUTE)
        except Exception:  # noqa: BLE001  a field the app cannot answer keeps what was read
            return field.value

        return whole if isinstance(whole, str) else field.value

    def _answer_replace(self, target: SaveTarget) -> bool:
        """Answer the replace prompt of the file the request named: only while the save panel is
        gone and the prompt names that file."""
        if self.should_stop() or not self.files.exists(target.path):
            return False
        prompt = self._dialog()
        if prompt is None:
            return False
        if self._holds_the_panel(prompt) or not savechecks.names_file(prompt, target.name):
            return False

        return self.press(CONFIRM_KEY)

    def _cancel_panel(self, target: SaveTarget) -> None:
        """Press a cancel button of a dialog this action's panel owns, found by walking."""
        if not self._opened:
            return
        snapshot = self._dialog()
        if snapshot is None:
            return
        if not self._holds_the_panel(snapshot) and not savechecks.names_file(snapshot, target.name):
            return
        for element in snapshot.elements:
            if element.role == "AXButton" and element.subrole == CANCEL_SUBROLE and element.handle is not None:
                savemenu.press(self.reader.ax, element.handle)

                return

    def _key(self, combo: str, handle: object = None) -> str | None:
        if self._focused_field(handle) is None or not self.press(combo):
            return "focus_lost"

        return None

    def _type(self, text: str, handle: object = None) -> str | None:
        if self._focused_field(handle) is None or not self.type_text(text):
            return "focus_lost"

        return None

    def _field_is(self, field: Element, wished: bool) -> Callable[[Snapshot], bool]:
        def arrived(snapshot: Snapshot) -> bool:
            focused = savechecks.focused_text(snapshot)

            return focused is not None and (focused.handle == field.handle) == wished

        return arrived

    @staticmethod
    def _panel_closed(snapshot: Snapshot) -> bool:
        return not snapshot.dialog

    def _dialog(self) -> Snapshot | None:
        """The dialog in front as it is now, or None when there is none or the stop was asked for."""
        if self.should_stop():
            return None
        snapshot = axtree.capture(self.reader, menus=False)

        return snapshot if snapshot.dialog else None

    def _panel_snapshot(self) -> Snapshot | None:
        """The panel as it is now, or None when it is gone, it is not the panel this action filled,
        or the stop was asked for."""
        snapshot = self._dialog()
        if snapshot is None or not self._holds_the_panel(snapshot):
            return None

        return snapshot

    def _holds_the_panel(self, snapshot: Snapshot) -> bool:
        """Whether a snapshot still holds the name field of the panel this action filled."""
        return savechecks.holds(snapshot, self._field_handle)

    def _focused_field(self, handle: object = None) -> Element | None:
        """The panel's focused field, only while the keyboard is in it and it is not protected."""
        field = savechecks.focused_text(self._panel_snapshot())
        if field is None or (handle is not None and field.handle != handle):
            return None

        return field

    def _name_field(self, snapshot: Snapshot | None) -> Element | None:
        """The panel's name field: the focused field the panel names as its own, else the focused one."""
        candidates = savechecks.focused_fields(snapshot)
        for element in candidates:
            if self._attribute(element.handle, IDENTIFIER_ATTRIBUTE) == NAME_FIELD_IDENTIFIER:
                return element

        return candidates[0] if candidates else None

    @staticmethod
    def _window(screen: Snapshot) -> object | None:
        return screen.binding.window if screen.binding is not None else None

    def _attribute(self, handle: object, name: str) -> object:
        if handle is None:
            return None
        try:
            return self.reader.ax.attr(handle, name)
        except Exception:  # noqa: BLE001  an attribute the app cannot answer is not there
            return None

    def _fail(self, action: Action, name: str) -> Result:
        if self.should_stop():
            return Result(STOPPED, action.line())

        return Result(FAILED, action.line(), message(self.language, name))

    def _wait_until(self, arrived: Callable[[Snapshot], bool]) -> Snapshot | None:
        deadline = self.now() + PANEL_WAIT_IN_SECONDS
        while not self.should_stop() and self.now() < deadline:
            snapshot = axtree.capture(self.reader, menus=False)
            if arrived(snapshot):
                return snapshot
            self.sleep(POLL_IN_SECONDS)

        return None
