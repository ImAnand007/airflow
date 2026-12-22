from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from . import backgroundedit, clickedagain, controlaction, strictness
from . import target as command_target
from .actions import Action
from .axtree import Element, Snapshot, quote_field, safety_rules
from .result import DONE, FAILED, Result, STOPPED
from .safety import Risk
from .stopflag import StopFlag

FIELD_DETAIL_CHARS = 80     # what the caller is told a written field now holds: enough to name it
LONGEST_FOCUS_IN_SECONDS = 0.08     # what a control is given to say it has the keyboard
LONGEST_SHOW_IN_SECONDS = 0.2     # what an app is given to show the keys it was sent before its field is read back
LONGEST_FIELD_AFTER_A_COMBO_IN_SECONDS = 0.6
POLL_IN_SECONDS = 0.01
EVERYWHERE_ROLES = frozenset({"AXApplication", "AXWindow", "AXWebArea"})     # said when no control has the keyboard
MOVING_CHARACTERS = frozenset("\n\t")     # these are keys of their own: they go to the next line or cell
TEXT_FIELD_CHUNK = 16       # characters a text field takes in one key event, which is what makes a long text quick


class LiveFieldHost(Protocol):
    reader: object
    stop: StopFlag
    dry_run: bool

    def _secure(self) -> bool: ...

    def _live_focused_handle(self, snapshot: Snapshot | None) -> object | None: ...

    def _focused_in_target(self) -> object | None: ...


def _accessibility(host: LiveFieldHost) -> object:
    return getattr(host.reader, "ax", None)


def _field_lost(host: LiveFieldHost, handle: object, snapshot: Snapshot | None) -> Callable[[], bool]:
    """Whether a write in progress must be abandoned: the user stopped, secure input, or the focus moved."""
    return lambda: host.stop.is_set() or host._secure() or handle != host._live_focused_handle(snapshot)


def wait_for_focus(host: LiveFieldHost, element: Element, snapshot: Snapshot | None) -> None:
    """Wait until the app says this control has the keyboard, for as long as one that never says it is given."""
    deadline = time.monotonic() + LONGEST_FOCUS_IN_SECONDS
    while element.handle is None or element.handle != host._live_focused_handle(snapshot):
        if time.monotonic() >= deadline or host.stop.is_set():
            clickedagain.find_again(host.reader, element, snapshot)
            return
        time.sleep(POLL_IN_SECONDS)


def finds_a_new_field(host: LiveFieldHost, snapshot: Snapshot | None) -> bool:
    """Give the field a shortcut brings up, such as the path of a file dialog, the time to take the keyboard."""
    if host.dry_run or not getattr(host._ctx, "is_after_a_combo", False):
        return False

    deadline = time.monotonic() + LONGEST_FIELD_AFTER_A_COMBO_IN_SECONDS
    while not _is_in_a_field(host, snapshot) and time.monotonic() < deadline and not host.stop.is_set():
        time.sleep(POLL_IN_SECONDS)

    return is_in_a_new_field(host, snapshot)


def is_in_a_new_field(host: LiveFieldHost, snapshot: Snapshot | None) -> bool:
    """Whether the last shortcut brought up a field after the read, and the keyboard is in it."""
    if snapshot is None or host.dry_run or not getattr(host._ctx, "is_after_a_combo", False):
        return False
    handle = host._live_focused_handle(snapshot)

    return _is_in_a_field(host, snapshot) and all(element.handle != handle for element in snapshot.elements)


def _is_in_a_field(host: LiveFieldHost, snapshot: Snapshot | None) -> bool:
    """Whether the keyboard is in a field for text that is not a secret."""
    handle = host._live_focused_handle(snapshot)
    try:
        attributes = _accessibility(host).attrs(handle, ["AXRole", "AXSubrole"]) if handle is not None else {}
    except Exception:  # noqa: BLE001  a vanished element holds no keyboard
        return False
    is_secret = attributes.get("AXSubrole") in (safety_rules().get("secure_subroles") or [])

    return attributes.get("AXRole") in backgroundedit.TEXT_EDITOR_ROLES and not is_secret


def shows_typed(accessibility: object, action: Action, element: Element | None) -> bool:
    """Whether a control that is not secret holds exactly what was typed into it."""
    if action.verb != "type" or element is None or element.secure or element.handle is None or accessibility is None:
        return False

    return bool(action.text) and backgroundedit.attribute_text(accessibility, element.handle) == action.text


def write(host: LiveFieldHost, action: Action, element: Element | None, snapshot: Snapshot | None,
          text: str) -> Result | None:
    """Write the live focused field's own content through accessibility, or None to type it.

    A window that is behind cannot take keys, so its focused field is written here. In front an app
    may show what is written this way and never apply it, so it happens only when keys would leave
    the end of the old value after the new one.
    """
    handle = element.handle if element is not None else None
    if action.target is not None or handle is None or element.seen:
        return None
    if handle != host._live_focused_handle(snapshot) or host._secure():
        return None

    behind = command_target.is_target_behind(host.reader)
    if behind and host._focused_in_target() is None:
        return None
    is_typed = element.in_web or MOVING_CHARACTERS & set(text)     # a page only hears real keys
    accessibility = _accessibility(host)
    if not behind and (is_typed or not backgroundedit.would_keys_repeat_the_tail(accessibility, handle, text)):
        return None

    before = backgroundedit.attribute_text(accessibility, handle)
    edit = backgroundedit.TextChange(handle, text, _field_lost(host, handle, snapshot))
    edited = backgroundedit.replace_text(accessibility, edit)
    if host.stop.is_set():
        return Result(STOPPED, action.line())
    if edited is None:
        return Result(FAILED, action.line(), "the focused field is not an editable text field") if behind else None
    if not edited:
        is_typed_instead = not behind and backgroundedit.attribute_text(accessibility, handle) == before
        return None if is_typed_instead else Result(FAILED, action.line(), "the focused field did not take the text")
    held = backgroundedit.attribute_text(accessibility, handle, "AXValue") or text

    return Result(DONE, action.line(), f'the focused field now holds "{quote_field(held, FIELD_DETAIL_CHARS)}"')


def text_detail(host: LiveFieldHost, action: Action, element: Element | None, snapshot: Snapshot | None,
                risk: Risk | None) -> str:
    """What a bare type left in the live field once the app could show it, so a value that came out wrong is seen."""
    handle = element.handle if element is not None else None
    if action.target is not None or element is None or handle is None:
        return ""
    if not controlaction.is_text_input(element):
        return ""
    if element.secure or host._secure() or (risk is not None and risk.kind == "credentials"):
        return ""
    if handle != host._live_focused_handle(snapshot):
        return ""

    held = _held_once_shown(host, handle, action.text or "")

    return "" if held is None else f'the focused field now holds "{quote_field(held, FIELD_DETAIL_CHARS)}"'


def _held_once_shown(host: LiveFieldHost, handle: object, text: str) -> str | None:
    """What a field holds as soon as the typed text is in it, or at the end of the time it is given to show it."""
    deadline = time.monotonic() + LONGEST_SHOW_IN_SECONDS
    while True:
        held = backgroundedit.attribute_text(_accessibility(host), handle, "AXValue")
        if held is None or text in held or time.monotonic() >= deadline or host.stop.is_set():
            return held
        time.sleep(POLL_IN_SECONDS)


def has_an_unnamed_place(host: LiveFieldHost, snapshot: Snapshot | None) -> bool:
    """Whether the keyboard is in a drawn surface or a group that has no name, such as the grid of a spreadsheet."""
    handle = None if strictness.is_strict() else host._live_focused_handle(snapshot)
    try:
        role = _accessibility(host).attr_raw(handle, "AXRole") if handle is not None else None
    except Exception:  # noqa: BLE001  a vanished element holds no keyboard
        return False

    return isinstance(role, str) and role not in EVERYWHERE_ROLES


def is_in_a_sheet(host: LiveFieldHost) -> bool:
    """Whether the text being typed goes in the cells of a sheet."""
    return bool(getattr(host._ctx, "is_in_a_sheet", False))


def typing_chunk(host: LiveFieldHost) -> int:
    """How many characters go in one key event: anything but a text field (a calculator, a list that
    selects as one types, a game) reads keys one by one, and given "1234+5678=" in one piece takes the "1"."""
    if host.dry_run:
        return TEXT_FIELD_CHUNK
    if is_in_a_sheet(host):     # its cells open and close with the keys of each letter
        return 1
    try:
        accessibility = _accessibility(host)
        front = host.reader.front() or {}
        focused = accessibility.attr_raw(accessibility.app_element(front["pid"]), "AXFocusedUIElement")
        role = accessibility.attr(focused, "AXRole") if focused is not None else None
    except Exception:  # noqa: BLE001  an app that cannot be asked gets its keys one by one
        return 1

    return TEXT_FIELD_CHUNK if role in backgroundedit.TEXT_EDITOR_ROLES else 1
