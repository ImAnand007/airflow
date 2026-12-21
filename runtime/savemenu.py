from __future__ import annotations

from collections.abc import Sequence

from .backgroundedit import Accessibility
from .snapshot import Element

SAVE_SHORTCUT = "cmd+s"
# The plain shift shortcut an app without the option variant reports for "save as"; in an app that
# hides save as behind the option key it reports the same shortcut for "duplicate" instead.
SAVE_AS_SHORTCUT = "cmd+shift+s"
SAVE_AS_WITH_OPTION_SHORTCUT = "cmd+shift+alt+s"
MENU_KIND = "menu"
MENU_SEPARATOR = " > "
PRESS = "AXPress"
# The app did not answer in time, which for a menu item is what opening a sheet looks like.
ACCEPTED = (0, -25204)


def save_entry(elements: Sequence[Element]) -> Element | None:
    """The app's save-as menu item: the one whose shortcut the app reports and whose own name is
    the app's word for save, so an unrelated command with that shortcut is never pressed."""
    items = _menu_items(elements)
    word = _save_word(items)
    shortcut = SAVE_AS_WITH_OPTION_SHORTCUT if _reports(items, SAVE_AS_WITH_OPTION_SHORTCUT) else SAVE_AS_SHORTCUT

    return next((element for element in items if element.shortcut == shortcut and element.enabled
                 and _named_like_save(element, word)), None)


def derived_save_as_shortcut(elements: Sequence[Element]) -> str | None:
    """The save-as shortcut an app hides behind the option key: when the menu reports the plain
    shift shortcut for another command (its duplicate entry) and no save-as item of its own, save
    as is the option variant of that shortcut."""
    items = _menu_items(elements)
    if save_entry(elements) is not None:
        return None
    word = _save_word(items)
    duplicate = next((element for element in items if element.shortcut == SAVE_AS_SHORTCUT
                      and element.enabled and not _named_like_save(element, word)), None)

    return SAVE_AS_WITH_OPTION_SHORTCUT if duplicate is not None else None


def press(accessibility: Accessibility, handle: object) -> bool:
    """Press an element through its own accessibility action."""
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, PRESS)
    except Exception:  # noqa: BLE001  a platform that cannot press it fails closed
        return False

    return (answer[0] if isinstance(answer, tuple) else answer) in ACCEPTED


def _menu_items(elements: Sequence[Element]) -> list[Element]:
    """The readable menu items of a screen."""
    return [element for element in elements if element.kind == MENU_KIND and element.handle is not None]


def _reports(items: Sequence[Element], shortcut: str) -> bool:
    """Whether any menu item reports this shortcut, whether or not it is enabled."""
    return any(element.shortcut == shortcut for element in items)


def _save_word(items: Sequence[Element]) -> str:
    """The app's own word for save: the name of the item its save shortcut belongs to."""
    item = next((element for element in items if element.shortcut == SAVE_SHORTCUT), None)

    return _own_name(item) if item is not None else ""


def _named_like_save(element: Element, word: str) -> bool:
    """Whether an item is named with the app's own word for save, which an unrelated command that
    reports the same shortcut (the app's duplicate entry) is not."""
    return not word or word in _own_name(element)


def _own_name(element: Element) -> str:
    """The last part of a menu item's path: the item's own title."""
    return element.label.rsplit(MENU_SEPARATOR, 1)[-1].strip()
