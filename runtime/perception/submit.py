from __future__ import annotations

from ..actions import Action
from ..axtree import VALUE_LIMIT
from ..clipboard_shortcuts import normalized_keys
from ..controlaction import is_editable_text
from ..ground import is_frame
from ..progress import edits
from ..revision import is_same_one, is_same_window
from ..safety import classify
from ..snapshot import Element, Snapshot


QUERY_KINDS = frozenset({"combobox", "searchfield"})
PLAIN_FIELD_KIND = "textfield"


def is_enter(action: Action) -> bool:
    """Match only an explicit, unmodified Enter."""
    return action.verb == "key" and normalized_keys(action.text or "") == "enter"


def _web_field(field: Element) -> bool:
    return field.in_web and field.kind in {*QUERY_KINDS, PLAIN_FIELD_KIND}


def focused_field(snapshot: Snapshot) -> Element | None:
    """Resolve a single readable query without a selected suggestion or modal."""
    if snapshot.dialog or snapshot.scope or snapshot.context_menu:
        return None
    if not snapshot.binding or snapshot.binding.page is None or not snapshot.binding.url:
        return None
    focused = [element for element in snapshot.elements if element.focused]
    if len(focused) != 1 or any(item.in_web and item.selected for item in snapshot.elements):
        return None
    field = focused[0]
    if not _web_field(field) or not is_editable_text(field) or field.seen or field.offscreen:
        return None
    if not is_frame(field.frame) or not field.value.strip() or len(field.value) >= VALUE_LIMIT:
        return None
    return field


def edit_matches(action: Action, previous: Snapshot, fresh: Snapshot) -> bool | None:
    """Check the readback of an explicit edit of a one-line web field, or return None for other steps.

    A query that reads back another value refuses the Enter after it. A plain field may write what it
    was given in a form of its own, so another value there proves nothing.
    """
    if action.verb != "type" or action.target is None:
        return None
    before = previous.get(action.target)
    if not before or not _web_field(before):
        return None
    field = focused_field(fresh)
    edit = edits.build(action, previous)
    is_read_back = bool(field and edit and is_same_window(previous, fresh) and is_same_one(before, field)
                        and field.frame == before.frame and edit.appears(fresh))

    return is_read_back or (False if before.kind in QUERY_KINDS else None)


def still_focused(action: Action, original: Snapshot, fresh: Snapshot) -> bool:
    """Require equal values, control identity and local risk on both sides of a refresh."""
    field = focused_field(original)
    return (field is not None and field == focused_field(fresh)
            and classify(action, original) == classify(action, fresh))
