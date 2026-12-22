from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import Protocol

from . import savechecks, savedialog, savemenu
from .savefiles import FileStore, SaveTarget
from .snapshot import Snapshot, quote_field

CONFIRM_KEY = "enter"
QUESTION_LIMIT = 240
_LONE_EXTENSION = re.compile(r"(?<![\w.])\.\w+")


class FilledPanel(Protocol):
    reader: object
    files: FileStore
    press: Callable[[str], bool]
    should_stop: Callable[[], bool]

    def _holds_the_panel(self, snapshot: Snapshot) -> bool: ...


def over(panel: FilledPanel) -> Snapshot | None:
    """The question in front once the panel this action filled is not what the keyboard is in."""
    front = savedialog.dialog(panel.reader, panel.should_stop)

    return None if front is None or panel._holds_the_panel(front) else front


def text(panel: FilledPanel, before: Snapshot) -> str:
    """What the app asked after the panel was confirmed: the texts and the buttons its dialog did not show before."""
    front = savedialog.dialog(panel.reader, panel.should_stop)
    if front is None:
        return ""
    known = _words(before)

    return quote_field(" / ".join(words for words in _words(front) if words not in known), QUESTION_LIMIT)


def _words(dialog: Snapshot) -> list[str]:
    return [*dialog.texts, *(element.label for element in dialog.elements if element.role == savedialog.BUTTON_ROLE)]


def keep_extension(panel: FilledPanel, target: SaveTarget) -> bool:
    """Press the one button that spells the extension asked for and no other, whatever the language around it."""
    front = savedialog.dialog(panel.reader, panel.should_stop)
    extension = os.path.splitext(target.name)[1].lower()
    keepers = [element.handle for element in (front.elements if front is not None else ())
               if element.role == savedialog.BUTTON_ROLE and element.enabled
               and _LONE_EXTENSION.findall(element.label.lower()) == [extension]]

    return len(keepers) == 1 and savemenu.press(panel.reader.ax, keepers[0])


def replace(panel: FilledPanel, target: SaveTarget) -> bool:
    """Answer the replace prompt of the file the request named: only while the save panel is
    gone and the prompt names that file."""
    if panel.should_stop() or not panel.files.exists(target.path):
        return False
    prompt = over(panel)

    return prompt is not None and savechecks.names_file(prompt, target.name) and panel.press(CONFIRM_KEY)
