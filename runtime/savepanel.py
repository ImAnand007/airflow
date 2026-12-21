from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from . import axtree, lang, savemenu
from .actions import Action
from .result import DONE, FAILED, Result, STOPPED
from .savefiles import (FileStore as FileStore, LocalFiles as LocalFiles, SaveTarget as SaveTarget,
                        appended_extension, paths, written_path)
from .snapshot import Element, Snapshot

GO_TO_FOLDER_SHORTCUT = "cmd+shift+g"
CONFIRM_KEY = "enter"
SELECT_ALL_KEY = "cmd+a"
PANEL_WAIT_IN_SECONDS = 4.0
POLL_IN_SECONDS = 0.1
TEXT_FIELD_ROLES = ("AXTextField", "AXSearchField", "AXComboBox")
NAME_FIELD_IDENTIFIER = "saveAsNameTextField"
CANCEL_SUBROLE = "AXCancelButton"
FALLBACK_LANGUAGE = "en"
HOME = "~"


def message(language: str, name: str) -> str:
    """One save failure wording in `language`, falling back to English."""
    for code in (language, FALLBACK_LANGUAGE):
        try:
            block = lang.load(code).fast.get("save")
        except KeyError:
            continue
        text = block.get(name) if isinstance(block, dict) else None
        if isinstance(text, str) and text:
            return text

    return name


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

    def save(self, action: Action) -> Result:
        """Save the document in front to the action's path through the app's save panel."""
        target = self._target(action)
        if isinstance(target, Result):
            return target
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
        for reason in (self._go_to_folder(field, target.folder), self._set_name(field, target.name)):
            if reason is not None:
                return self._fail(action, reason)

        return self._confirm(action, field, target, started)

    def _panel(self, action: Action, screen: Snapshot) -> Snapshot | Result:
        """The panel to fill: the one already open in the window, or the one a save command opens."""
        if screen.dialog:
            if self._name_field(screen) is not None:
                return screen
            return self._fail(action, "dialog_open")
        reason = self._open(action, screen)
        if reason is not None:
            return reason
        panel = self._wait_until(lambda snapshot: bool(snapshot.dialog))
        if panel is None:
            return self._fail(action, "no_panel")

        return panel

    def _open(self, action: Action, screen: Snapshot) -> Result | None:
        """Open the save panel: the plain save when the document has no file, else the save-as entry."""
        if self._document_path(screen):
            entry = savemenu.save_entry(screen.elements)
            if entry is None:
                return self._fail(action, "no_save_as")
            self._opened = True
            if not savemenu.press(self.reader.ax, entry.handle):
                return self._fail(action, "no_panel")

            return None
        if self.should_stop() or not self.press(savemenu.SAVE_SHORTCUT):
            return self._fail(action, "no_panel")
        self._opened = True

        return None

    def _document_path(self, screen: Snapshot) -> str:
        """The file the window in front already has, or "" when the document has none."""
        value = self._attribute(self._window(screen), "AXDocument")

        return value.strip() if isinstance(value, str) else ""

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

    def _target(self, action: Action) -> SaveTarget | Result:
        raw = (action.text or "").strip()
        if not raw:
            return self._fail(action, "no_name")
        path = os.path.realpath(os.path.expanduser(raw))
        home = os.path.realpath(os.path.expanduser(HOME))
        if not path.startswith(home + os.sep):
            return self._fail(action, "outside_home")
        folder, name = os.path.split(path)
        if not name:
            return self._fail(action, "no_name")
        if not self.files.is_folder(folder):
            return self._fail(action, "no_folder")

        return SaveTarget(path, folder, name)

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

    def _confirm(self, action: Action, field: Element, target: SaveTarget, started: float) -> Result:
        shown = self._focused_text(self._panel_snapshot())
        is_same_field = shown is not None and shown.handle == field.handle
        extension = appended_extension(shown.value or "", target.name) if is_same_field else ""
        reason = self._key(CONFIRM_KEY, field.handle)
        if reason is not None:
            return self._fail(action, reason)
        closed = self._wait_until(self._panel_closed) is not None
        replaced = False
        if not closed and self._answer_replace(target, extension):
            replaced = True
            closed = self._wait_until(self._panel_closed) is not None
        if not closed:
            self._cancel_panel()
            return self._fail(action, "panel_stuck")
        path = written_path(self.files, target, extension, started)
        if path is None:
            return self._fail(action, "not_written")

        return Result(DONE, action.line(), f"replaced {path}" if replaced else path)

    def _answer_replace(self, target: SaveTarget, extension: str) -> bool:
        """Answer the panel's replace prompt, for a file that is there at one of the paths asked."""
        if self.should_stop() or not any(self.files.exists(path) for path in paths(target.path, extension)):
            return False

        return self.press(CONFIRM_KEY)

    def _cancel_panel(self) -> None:
        """Press a panel's own cancel button, found by walking, but only one this action opened."""
        if not self._opened:
            return
        snapshot = self._panel_snapshot()
        for element in snapshot.elements if snapshot is not None else ():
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
            focused = self._focused_text(snapshot)

            return focused is not None and (focused.handle == field.handle) == wished

        return arrived

    @staticmethod
    def _panel_closed(snapshot: Snapshot) -> bool:
        return not snapshot.dialog

    def _panel_snapshot(self) -> Snapshot | None:
        """The panel as it is now, or None when it is gone or the stop was asked for."""
        if self.should_stop():
            return None
        snapshot = axtree.capture(self.reader, menus=False)

        return snapshot if snapshot.dialog else None

    def _focused_field(self, handle: object = None) -> Element | None:
        """The panel's focused field, only while the keyboard is in it and it is not protected."""
        field = self._focused_text(self._panel_snapshot())
        if field is None or (handle is not None and field.handle != handle):
            return None

        return field

    def _name_field(self, snapshot: Snapshot | None) -> Element | None:
        """The panel's name field: the focused field the panel names as its own, else the focused one."""
        candidates = _focused_fields(snapshot)
        for element in candidates:
            if self._attribute(element.handle, "AXIdentifier") == NAME_FIELD_IDENTIFIER:
                return element

        return candidates[0] if candidates else None

    @staticmethod
    def _focused_text(snapshot: Snapshot | None) -> Element | None:
        candidates = _focused_fields(snapshot)

        return candidates[0] if candidates else None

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


def _focused_fields(snapshot: Snapshot | None) -> list[Element]:
    """The focused, unprotected text fields of a snapshot, in reading order."""
    if snapshot is None:
        return []

    return [element for element in snapshot.elements
            if element.focused and element.role in TEXT_FIELD_ROLES and not element.secure]
