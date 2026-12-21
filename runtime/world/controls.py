from __future__ import annotations

import re
from dataclasses import replace

from ..actions import Action
from ..actiontext import escape
from ..clipboard_shortcuts import normalized_keys
from ..controlaction import is_editable_text
from ..grounding import words
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND

CONTENT_KINDS = frozenset(("row", "cell", "link", "icon", "column", "dockitem"))
# An item of the menu bar is always listed, and a drawing surface is named by its size: neither is news.
NEVER_NEWS = frozenset(("menu", SURFACE_KIND))
SIGN = re.compile(r"^[-+\u2212](?=\d)|[-+\u2212#<>]$")      # all that tells `Zoom +` from `Zoom -`, or `C` from `C#`
COLUMN_SEPARATOR = " | "               # how a read joins the texts inside a row that has no name of its own
NAMED_VERBS = frozenset(("press", "open", "menu", "focus", "type", "paste"))
KEYBOARD_VERBS = frozenset(("type", "paste"))
APP_MODIFIERS = frozenset(("cmd", "ctrl", "alt"))
MAX_LABEL_CHARACTERS = 80
MAX_APPEARED = 12


def describe(element: Element) -> str:
    """A control as its kind and quoted name: `button "Save"`."""
    return f'{element.kind} "{escape(_name(element))}"'


def named(action: Action, snapshot: Snapshot) -> Action | None:
    """A line that ran on this read, in the form that finds its control again.

    None when its control could not be told apart from the others on another read.
    """
    if action.finds_itself:
        return action
    if action.verb == "key":
        return _named_key(action, snapshot)
    if action.target is None:
        return action

    element = snapshot.get(action.target)
    if element is None or action.start is not None or action.verb not in NAMED_VERBS:
        return None
    if action.verb == "type" and not element.label.strip() and is_editable_text(element):
        return replace(action, target=None, raw="") if _keyboard(snapshot) is element else None

    return _on(action, element, snapshot)


def resolve(action: Action, snapshot: Snapshot) -> Action | None:
    """The line as it may run on this read, or None while it may not.

    A named control must be the only one of its kind and name, enabled, and hold the keyboard when a key
    goes to it. Text with no control of its own needs an editable field that has the keyboard.
    """
    if action.target is not None or action.verb == "run":
        return None
    focused = _keyboard(snapshot)
    if not action.kind:
        has_field = focused is not None and is_editable_text(focused)
        return action if has_field or action.verb not in KEYBOARD_VERBS else None

    element = _only(action.kind, action.label, snapshot)
    if element is None or not element.enabled:
        return None
    if action.verb == "key":
        return replace(action, kind="", label="", raw="") if element is focused else None

    return replace(action, target=element.id, kind="", label="", raw="")


def is_shown(control: Action, snapshot: Snapshot) -> bool:
    """Whether a read holds a control of the kind and name this line gives."""
    return bool(_matches(control.kind, control.label, snapshot))


def appeared(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    """The controls on `after` that were not on `before`, those that are not content first."""
    known = {describe(element) for element in before.elements}
    news = [element for element in after.elements if _is_news(element) and describe(element) not in known]
    news.sort(key=lambda element: element.kind in CONTENT_KINDS)

    return tuple(dict.fromkeys(map(describe, news)))[:MAX_APPEARED]


def _named_key(action: Action, snapshot: Snapshot) -> Action | None:
    if APP_MODIFIERS & set(normalized_keys(action.text or "").split("+")):
        return action

    focused = _keyboard(snapshot)
    return None if focused is None else _on(action, focused, snapshot)


def _on(action: Action, element: Element, snapshot: Snapshot) -> Action | None:
    if not _has_lasting_name(element) or not element.enabled:
        return None
    if _only(element.kind, _name(element), snapshot) is not element:
        return None

    return replace(action, target=None, kind=element.kind, label=_name(element), raw="")


def _name(element: Element) -> str:
    """What tells an element apart: the first column of a row read column by column, else its whole label."""
    label = element.label.strip()
    if element.kind in CONTENT_KINDS and element.child_derived:
        return label.partition(COLUMN_SEPARATOR)[0]

    return label


def _has_lasting_name(element: Element) -> bool:
    """Whether the name is the control's own: text found inside a button is the user's content."""
    is_borrowed = element.child_derived and element.kind not in CONTENT_KINDS

    return _is_readable(element) and not is_borrowed and 0 < len(_name(element)) <= MAX_LABEL_CHARACTERS


def _is_readable(element: Element) -> bool:
    return not element.secure and not element.seen


def _is_news(element: Element) -> bool:
    return _has_lasting_name(element) and element.kind not in NEVER_NEWS and not element.offscreen


def _matches(kind: str, label: str, snapshot: Snapshot) -> list[Element]:
    wanted = _folded(label)

    return [element for element in snapshot.elements
            if wanted and element.kind == kind and _is_readable(element)
            and wanted in (_folded(_name(element)), _folded(element.label))]


def _only(kind: str, label: str, snapshot: Snapshot) -> Element | None:
    """The one match, counting a disabled twin: pressing the other one would be a guess."""
    matches = _matches(kind, label, snapshot)

    return matches[0] if len(matches) == 1 else None


def _folded(label: str) -> str:
    label = label.strip()

    return " ".join([words(label), *SIGN.findall(label)]).strip() or label


def _keyboard(snapshot: Snapshot) -> Element | None:
    focused = [element for element in snapshot.elements if element.focused]

    return focused[0] if len(focused) == 1 else None
