from __future__ import annotations

import unicodedata

from .. import safety
from ..actions import Action
from ..snapshot import Element, Snapshot
from .privacy import is_content, mentions

MENU_SEPARATOR = " > "
NUMBERS = frozenset("123456789")


def commands(snapshot: Snapshot, app: str) -> dict[str, str]:
    """The commands in the menus of the app in front, each with its shortcut.

    A read of a window already lists its menus from the accessibility tree, without opening them. Only a command
    with a shortcut is kept: history, bookmarks, recent files and window lists have none.
    """
    if (snapshot.app or {}).get("bundle_id") != app:
        return {}

    return {element.label: element.shortcut for element in snapshot.elements
            if element.kind == "menu" and _has_lasting_shortcut(element) and _is_of_the_app(element, snapshot)}


def item_of(label: str) -> str:
    """What a command is called inside its menu: `New Folder` in `File > New Folder`."""
    return label.partition(MENU_SEPARATOR)[2]


def _has_lasting_shortcut(element: Element) -> bool:
    """Whether a shortcut belongs to the command: a numbered one goes to whatever window or account has that place."""
    return bool(element.shortcut) and element.shortcut.isprintable() and element.shortcut[-1] not in NUMBERS


def _is_of_the_app(element: Element, snapshot: Snapshot) -> bool:
    """Whether a command is harmless and names nothing of the user: `Undo Rename of “Taxes”` quotes a file."""
    item, window = item_of(element.label), (snapshot.window, str((snapshot.app or {}).get("name") or ""))
    is_quoting = any(character == '"' or unicodedata.category(character) == "Pi" for character in item)
    if not item or is_quoting or is_content(item) or mentions(item, window):
        return False

    return safety.classify(Action("press", target=element.id), snapshot, element) is None
