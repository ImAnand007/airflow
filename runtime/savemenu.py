from __future__ import annotations

from collections.abc import Sequence

from .backgroundedit import Accessibility
from .snapshot import Element

# Save As, or the duplicate the platform offers: never the plain Save, which writes the open
# document in place and leaves the person's original file changed.
SAVE_AS_SHORTCUT = "cmd+shift+s"
SAVE_SHORTCUT = "cmd+s"
MENU_SEPARATOR = " > "
PRESS = "AXPress"
# The app did not answer in time, which for a menu item is what opening a sheet looks like.
ACCEPTED = (0, -25204)


def save_entry(elements: Sequence[Element]) -> Element | None:
    """The save entry of the menu bar's first document menu: by role and place, not by its name."""
    menus = [element for element in elements if element.kind == "menu"]
    for name in dict.fromkeys(_menu_name(element.label) for element in menus):
        items = [element for element in menus if _menu_name(element.label) == name]
        for shortcut in (SAVE_AS_SHORTCUT, SAVE_SHORTCUT):
            found = next((element for element in items if element.shortcut == shortcut
                          and element.enabled and element.handle is not None), None)
            if found is not None:
                return found

    return None


def press(accessibility: Accessibility, handle: object) -> bool:
    """Press a menu item through its own accessibility action."""
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, PRESS)
    except Exception:  # noqa: BLE001  a platform that cannot press it fails closed
        return False

    return (answer[0] if isinstance(answer, tuple) else answer) in ACCEPTED


def _menu_name(label: str) -> str:
    return label.split(MENU_SEPARATOR, 1)[0].strip()
