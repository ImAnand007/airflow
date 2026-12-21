from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from . import axtree, lang, savemenu
from .actions import Action
from .result import DONE, FAILED, Result, STOPPED
from .savefiles import FileStore as FileStore, LocalFiles as LocalFiles
from .snapshot import Element, Snapshot

GO_TO_FOLDER_SHORTCUT = "cmd+shift+g"
CONFIRM_KEY = "enter"
SELECT_ALL_KEY = "cmd+a"
PANEL_WAIT_IN_SECONDS = 4.0
POLL_IN_SECONDS = 0.1
TEXT_FIELD_ROLES = ("AXTextField", "AXSearchField", "AXComboBox")
FOLDER_POPUP_ROLE = "AXPopUpButton"
FALLBACK_LANGUAGE = "en"
HOME = "~"


@dataclass(frozen=True)
class SaveTarget:
    path: str
    folder: str
    name: str
    exists: bool = False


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


def save(actuator: Actuator, action: Action, snapshot: Snapshot | None, language: str) -> Result:
    """Save the document in front to the action's path through the system's save-as panel."""
    panel = SavePanel(actuator.reader, actuator._press, actuator._type_text, actuator.stop.is_set, language)
    return panel.save(action, snapshot)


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
    _window: tuple[object, str] | None = field(default=None, init=False, repr=False, compare=False)

    def save(self, action: Action, snapshot: Snapshot | None = None) -> Result:
        """Save the document in front to the action's path through the system's save-as panel."""
        target = self._target(action)
        if isinstance(target, Result):
            return target
        if snapshot is not None and not snapshot.elements:
            return self._fail(action, "no_document")
        if snapshot is not None and snapshot.window:
            self._window = ((snapshot.app or {}).get("pid"), snapshot.window)
        started = self.now()
        panel = self._panel(action, snapshot)
        if isinstance(panel, Result):
            return panel
        field = self._in_field(panel)
        if field is None:
            return self._fail(action, "no_name_field")
        for reason in (self._go_to_folder(field, target.folder), self._set_name(field, target.name),
                       self._read_back(field, target)):
            if reason is not None:
                return self._fail(action, reason)

        return self._confirm(action, field, target, started)

    def _panel(self, action: Action, snapshot: Snapshot | None) -> Snapshot | Result:
        """The panel to fill: the one already open in the target window, or the one the save opens."""
        if snapshot is not None and snapshot.dialog:
            if self._in_field(snapshot) is not None:
                return snapshot
            return self._fail(action, "dialog_open")
        if self.should_stop() or not self.press(savemenu.SAVE_AS_SHORTCUT):
            return self._fail(action, "no_panel")
        panel = self._wait_until(self._panel_appeared)
        if panel is not None:
            return panel

        return self._open_by_menu(action, snapshot)

    def _open_by_menu(self, action: Action, snapshot: Snapshot | None) -> Snapshot | Result:
        """The panel the app's own save menu entry opens, when the shortcut did not open one."""
        entry = savemenu.save_entry(snapshot.elements if snapshot is not None else ())
        if entry is None:
            return self._fail(action, "no_panel")
        if not savemenu.press(self.reader.ax, entry.handle):
            return self._fail(action, "no_panel_menu")
        panel = self._wait_until(self._panel_appeared)
        if panel is None:
            return self._fail(action, "no_panel_menu")

        return panel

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

        return SaveTarget(path, folder, name, exists=self.files.exists(path))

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

    def _read_back(self, field: Element, target: SaveTarget) -> str | None:
        snapshot = self._panel_snapshot()
        focused = self._in_field(snapshot)
        if focused is None or focused.handle != field.handle:
            return "focus_lost"
        if not self._shows_folder(snapshot, target.folder):
            return "mismatch"
        if not _name_matches(focused.value, target.name):
            return "mismatch"

        return None

    def _confirm(self, action: Action, field: Element, target: SaveTarget, started: float) -> Result:
        reason = self._key(CONFIRM_KEY, field.handle)
        if reason is not None:
            return self._fail(action, reason)
        replaced = self._wait_until(self._panel_closed) is None
        if replaced and not self._answer_replace(target):
            return self._fail(action, "panel_stuck")
        if replaced and self._wait_until(self._panel_closed) is None:
            return self._fail(action, "panel_stuck")
        if not self.files.written_since(target.path, started):
            return self._fail(action, "not_written")

        return Result(DONE, action.line(), f"replaced {target.path}" if replaced else target.path)

    def _answer_replace(self, target: SaveTarget) -> bool:
        """Answer the panel's replace prompt with its default button, for the path the request named."""
        if self.should_stop() or not self.files.exists(target.path):
            return False

        return self.press(CONFIRM_KEY)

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
            focused = self._in_field(snapshot)
            if focused is None:
                return False

            return (focused.handle == field.handle) == wished

        return arrived

    def _panel_appeared(self, snapshot: Snapshot) -> bool:
        if not snapshot.dialog:
            return False
        if self._window is None:
            return True
        pid, title = self._window

        return (snapshot.app or {}).get("pid") == pid and snapshot.window == title

    def _panel_snapshot(self) -> Snapshot | None:
        """The target window's dialog as it is now, or None when it is gone or not the panel."""
        if self.should_stop():
            return None
        snapshot = axtree.capture(self.reader, menus=False)
        if not self._panel_appeared(snapshot):
            return None

        return snapshot

    def _focused_field(self, handle: object = None) -> Element | None:
        """The panel's focused field, only while the keyboard is in it and it is not protected."""
        field = self._in_field(self._panel_snapshot())
        if field is None or (handle is not None and field.handle != handle):
            return None

        return field

    @staticmethod
    def _in_field(snapshot: Snapshot | None) -> Element | None:
        for element in snapshot.elements if snapshot is not None else ():
            if element.focused and element.role in TEXT_FIELD_ROLES and not element.secure:
                return element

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

    @staticmethod
    def _panel_closed(snapshot: Snapshot) -> bool:
        return not snapshot.dialog

    @staticmethod
    def _shows_folder(snapshot: Snapshot, folder: str) -> bool:
        """Whether any folder control of the panel shows the folder asked for."""
        values = [(element.value or element.label).strip()
                  for element in snapshot.elements if element.role == FOLDER_POPUP_ROLE]

        return any(_folder_matches(value, folder) for value in values)


def _folder_matches(shown: str, folder: str) -> bool:
    """Whether the folder the panel shows is the one asked for; a panel may show only its name."""
    text = shown.strip()
    if not text:
        return False
    if os.path.realpath(os.path.expanduser(text)) == os.path.realpath(folder):
        return True

    return os.path.basename(os.path.normpath(text)) == os.path.basename(os.path.normpath(folder))


def _name_matches(shown: str, name: str) -> bool:
    """Whether the name the panel shows is the one asked for; a panel may hide the extension."""
    text = shown.strip()

    return bool(text) and (text == name or text == os.path.splitext(name)[0])
