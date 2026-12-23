from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from functools import lru_cache

from ..actions import Action
from ..actiontext import escape
from ..clipboard_shortcuts import normalized_keys
from ..controlaction import is_editable_text
from ..grounding import words
from ..host.events import MEDIA
from ..progress.edits import SELECTIONS, TOGGLES
from ..safety import Risk, classify
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND
from .fields import PLACEHOLDER
from .schema import Performed

CONTENT_KINDS = frozenset(("row", "cell", "link", "icon", "column", "dockitem"))
ITEM_KINDS = frozenset(("row", "cell", "icon"))                        # one item of a list, whichever way it is shown
LIST_KINDS = frozenset(("list", "outline", "table", "browser", "grid"))
STATEFUL = TOGGLES | SELECTIONS
# An item of the menu bar is always listed, and a drawing surface is named by its size: neither is news.
NEVER_NEWS = frozenset(("menu", SURFACE_KIND))
SIGN = re.compile(r"^[-+\u2212](?=\d)|[-+\u2212#<>]$")      # all that tells `Zoom +` from `Zoom -`, or `C` from `C#`
COLUMN_SEPARATOR = " | "               # how a read joins the texts inside a row that has no name of its own
NAMED_VERBS = frozenset(("press", "open", "menu", "focus", "type", "paste"))
KEYBOARD_VERBS = frozenset(("type", "paste"))
CHANGES_APP = frozenset(("open_app", "open_path", "open_url"))
# Keys that act the same wherever the keyboard is: a shortcut of the app, or a key of the whole system.
APP_KEYS = frozenset(("cmd", "ctrl", "alt", *MEDIA))
FLIP_KEYS = frozenset(("playpause", "mute"))        # the media keys that turn off what is on
MAX_LABEL_CHARACTERS = 80
MAX_APPEARED = 12


def describe(element: Element) -> str:
    """A control as its kind and quoted name: `button "Save"`."""
    return f'{element.kind} "{escape(_name(element))}"'


def described(action: Action, snapshot: Snapshot) -> Action:
    """A line with the kind and name of its control, even when they would not find it again."""
    element = snapshot.get(action.target) if action.target is not None else None

    return action if element is None else replace(action, kind=element.kind, label=_name(element))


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
    if action.verb == "type" and _is_unnamed_field(element):
        return replace(action, target=None, raw="") if _keyboard(snapshot) is element else None

    return _on(action, element, snapshot)


def resolve(action: Action, snapshot: Snapshot) -> Action | None:
    """The line as it may run on this read, or None while it may not.

    A named control must be the only one of its kind and name, enabled, and hold the keyboard when a key
    goes to it. Text or a key with no control of its own needs an editable field that has the keyboard.
    """
    if action.target is not None or action.verb == "run":
        return None
    focused = _keyboard(snapshot)
    if not action.kind:
        has_field = focused is not None and is_editable_text(focused)
        return action if has_field or not _needs_the_keyboard(action) else None

    element = _only(action.kind, action.label, snapshot)
    if element is None or not element.enabled:
        return None
    if action.verb == "key":
        has_keyboard = element is focused or focused is not None and _is_chosen_in(focused, element)
        return replace(action, kind="", label="", raw="") if has_keyboard else None

    return replace(action, target=element.id, kind="", label="", raw="")


def has_text(action: Action, snapshot: Snapshot) -> bool:
    """Whether the field a line writes in holds a text already."""
    field = _only(action.kind, action.label, snapshot) if action.kind else _keyboard(snapshot)

    return action.verb in KEYBOARD_VERBS and field is not None and bool(field.value)


def is_shown(control: Action, snapshot: Snapshot) -> bool:
    """Whether a read holds a control of the kind and name this line gives."""
    return bool(_matches(control.kind, control.label, snapshot))


def state(element: Element) -> str:
    """Whether a control is "on" or "off", "" when the read does not tell: an item of a menu only shows a mark."""
    if not _is_readable(element):
        return ""
    if element.selected and element.kind in STATEFUL or element.marked:
        return "on"

    return "off" if element.kind in STATEFUL else ""


def holds(control: Action, wanted: str, snapshot: Snapshot) -> bool:
    """Whether the control this line names is on a read in the wanted state."""
    element = _only(control.kind, control.label, snapshot)

    return element is not None and (state(element) or "off") == wanted


def sets_state(action: Action) -> bool:
    """Whether a line changes the state of its control, when that control holds one."""
    return bool(action.kind) and (action.verb == "press" or (action.verb, action.text) == ("key", "space"))


def is_flip(action: Action, snapshot: Snapshot) -> bool:
    """Whether a line would turn off what is on, or on what is off: a tab or a radio button only turns on."""
    if action.verb == "key" and action.text in FLIP_KEYS:
        return True
    element = _only(action.kind, action.label, snapshot) if sets_state(action) else None

    return element is not None and element.kind not in SELECTIONS and bool(state(element))


def turns_off(action: Action, snapshot: Snapshot) -> bool:
    """Whether a press would turn off a checkbox or a switch that is on."""
    return action.verb == "press" and action.kind in TOGGLES and holds(action, "on", snapshot)


def witnessed(step: Performed, before: Snapshot, after: Snapshot) -> Performed:
    """A step with what the read after it shows: what it brought up, and the state or the app it left."""
    app, news = after.app or {}, appeared(before, after)
    bundle = str(app.get("bundle_id") or "")
    if step.action.verb in CHANGES_APP:
        return replace(step, app=bundle or step.app, app_name=str(app.get("name") or step.app_name), appeared=news)

    if bundle != step.app:
        return step

    return replace(step, appeared=news, state=_state_left(step, before, after),
                   has_closed_a_menu=before.context_menu and not after.context_menu)


def appeared(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    """The controls on `after` that were not on `before`, those that are not content first."""
    known = {(element.kind, _name(element)) for element in before.elements}
    news = [element for element in after.elements
            if (element.kind, _name(element)) not in known and _is_news(element)]
    news.sort(key=lambda element: element.kind in CONTENT_KINDS)

    return tuple(dict.fromkeys(map(describe, news)))[:MAX_APPEARED]


def foreseen_risk(action: Action, app: Mapping[str, object]) -> Risk | None:
    """The risk of a line in an app by its words alone, before its control is on a read."""
    control = Element(1, "", action.kind, action.label, focused=True)
    screen = Snapshot(dict(app), elements=[control] if action.kind else [])
    target = 1 if action.kind and action.verb != "key" else None

    return classify(replace(action, target=target, kind="", label=""), screen)


def _state_left(step: Performed, before: Snapshot, after: Snapshot) -> str:
    """The state a step left its control in, "" while the read does not show that the step decided it.

    A control that is gone, as a done item that leaves its list, keeps the state an earlier read told.
    """
    was, now = (_only(step.action.kind, step.action.label, screen) for screen in (before, after))
    if was is None or now is None:
        return step.state
    is_chosen = now.kind in SELECTIONS and state(now) == "on"

    return (state(now) or "off") if is_chosen or state(now) != state(was) else ""


def _named_key(action: Action, snapshot: Snapshot) -> Action | None:
    if not _needs_the_keyboard(action):
        return action

    focused = _keyboard(snapshot)
    if focused is None:
        return None

    chosen = [element for element in snapshot.elements if _is_chosen_in(focused, element)]
    rows = [element for element in chosen if element.kind != "cell"] or chosen
    if len(rows) == 1:
        return _on(action, rows[0], snapshot)

    return action if _is_unnamed_field(focused) else _on(action, focused, snapshot)


def _is_chosen_in(focused: Element, element: Element) -> bool:
    """Whether a key goes to this item: it is the chosen one of the list that has the keyboard."""
    if focused.kind not in LIST_KINDS or element.kind not in ITEM_KINDS or not element.selected:
        return False
    if focused.frame is None or element.frame is None:
        return False
    left, top, width, height = focused.frame
    x, y = element.frame[0] + element.frame[2] / 2, element.frame[1] + element.frame[3] / 2

    return left <= x <= left + width and top <= y <= top + height


def _needs_the_keyboard(action: Action) -> bool:
    if action.verb == "key":
        return not APP_KEYS & set(normalized_keys(action.text or "").split("+"))

    return action.verb in KEYBOARD_VERBS


def _is_unnamed_field(element: Element) -> bool:
    return not element.label.strip() and is_editable_text(element)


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
    """Whether the name is the control's own: text found inside a button is the user's content.

    Braces in a name would read as the place of a parameter once stored.
    """
    name = _name(element)
    is_borrowed = element.child_derived and element.kind not in CONTENT_KINDS or PLACEHOLDER.search(name)

    return _is_readable(element) and not is_borrowed and 0 < len(name) <= MAX_LABEL_CHARACTERS


def _is_readable(element: Element) -> bool:
    return not element.secure and not element.seen


def _is_news(element: Element) -> bool:
    return _has_lasting_name(element) and element.kind not in NEVER_NEWS and not element.offscreen


def _matches(kind: str, label: str, snapshot: Snapshot) -> list[Element]:
    """The controls of this kind and name. An item of a list is a row in one view of it and an icon in another."""
    wanted = _folded(label)
    found = [element for element in snapshot.elements
             if wanted and (element.kind == kind or {element.kind, kind} <= ITEM_KINDS) and _is_readable(element)
             and wanted in (_folded(_name(element)), _folded(element.label))]

    return [element for element in found if element.kind == kind] or found


def _only(kind: str, label: str, snapshot: Snapshot) -> Element | None:
    """The one match, in view when any is, counting a disabled twin: pressing the other one would be a guess."""
    matches = _matches(kind, label, snapshot)
    candidates = [element for element in matches if not element.offscreen] or matches

    return candidates[0] if len(candidates) == 1 else None


@lru_cache(maxsize=4096)
def _folded(label: str) -> str:
    label = label.strip()

    return " ".join([words(label), *SIGN.findall(label)]).strip() or label


def _keyboard(snapshot: Snapshot) -> Element | None:
    focused = [element for element in snapshot.elements if element.focused]

    return focused[0] if len(focused) == 1 else None
