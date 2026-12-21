from __future__ import annotations

from collections.abc import Sequence

from .backgroundedit import Accessibility
from .snapshot import Element

SAVE_SHORTCUT = "cmd+s"
# The shortcut an app without the option variant reports for "save as"; in an app that has the
# option variant it reports the same shortcut for "duplicate" instead.
SAVE_AS_SHORTCUT = "cmd+shift+s"
SAVE_AS_WITH_OPTION_SHORTCUT = "cmd+shift+alt+s"
MENU_KIND = "menu"
PRESS = "AXPress"
# The app did not answer in time, which for a menu item is what opening a sheet looks like.
ACCEPTED = (0, -25204)


def save_entry(elements: Sequence[Element]) -> Element | None:
    """The app's save-as menu item, chosen by the shortcut the app's own menu reports."""
    items = [element for element in elements if element.kind == MENU_KIND and element.handle is not None]
    shortcut = SAVE_AS_WITH_OPTION_SHORTCUT if _reports(items, SAVE_AS_WITH_OPTION_SHORTCUT) else SAVE_AS_SHORTCUT

    return next((element for element in items if element.shortcut == shortcut and element.enabled), None)


def press(accessibility: Accessibility, handle: object) -> bool:
    """Press an element through its own accessibility action."""
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, PRESS)
    except Exception:  # noqa: BLE001  a platform that cannot press it fails closed
        return False

    return (answer[0] if isinstance(answer, tuple) else answer) in ACCEPTED


def _reports(items: Sequence[Element], shortcut: str) -> bool:
    """Whether any menu item reports this shortcut, whether or not it is enabled."""
    return any(element.shortcut == shortcut for element in items)
