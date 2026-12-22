from __future__ import annotations

from ..actions import Action
from ..binding import is_same_title
from ..consent import deletion_state_matches, focus_matches, selected_rows, selection_matches
from ..controlaction import is_editable_text
from ..lookidentity import WINDOW_ROLE
from ..revision import is_same_element, is_same_one, is_same_window
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND
from . import editor, submit
from .schema import Region

ON_ONE_CONTROL = frozenset({"type", "press", "open", "draw", "focus", "select_text"})
ON_TEXT = frozenset({"type", "focus", "select_text"})


def match_destination(action: Action, original: Snapshot, fresh: Snapshot, frame: Region) -> bool:
    """Match a semantic action to an exact live destination after a content notification."""
    if action.target2 is not None or not _same_context(original, fresh):
        return False
    native = editor.matches(action, original, fresh)
    if native is not None:
        return native
    if action.start is not None:
        return _match_surface(action, original, fresh, frame)
    if submit.is_enter(action):
        return submit.still_focused(action, original, fresh)
    if action.verb == "key":
        return deletion_state_matches(original, fresh)
    if action.verb == "scroll" and action.target is None:
        return True
    if action.verb in {"copy", "select_text"} and action.target is None and action.text is not None:
        return original.texts == fresh.texts and _same_values(original, fresh)
    if action.verb not in ON_ONE_CONTROL or action.target is None:
        return False

    prior = original.get(action.target)
    current = fresh.get(action.target)
    if prior is None or current is None or not _native_target(prior):
        return False
    return prior == current and is_same_element(original, fresh, action)


def _match_surface(action: Action, original: Snapshot, fresh: Snapshot, frame: Region) -> bool:
    if action.verb not in {"press", "open", "menu", "drag", "draw"} or action.target is None:
        return False
    surface = original.get(action.target)
    if not surface or surface.kind != SURFACE_KIND or not _same_values(original, fresh):
        return False
    if not surface.seen:
        return _native_target(surface) and fresh.get(action.target) == surface
    if surface.role != WINDOW_ROLE or surface.handle is not None or surface.frame != list(frame):
        return False
    if fresh.get(action.target) is not None or original.texts != fresh.texts:
        return False

    # The picture adds this surface after the accessibility read. Its original watch checks both endpoints.
    fresh.add([surface])
    return True


def _native_target(element: Element) -> bool:
    return (element.handle is not None and not element.seen and not element.secure
            and not element.offscreen and element.enabled and bool(element.frame))


def _same_values(original: Snapshot, fresh: Snapshot) -> bool:
    before = [element for element in original.elements if not element.seen and element.kind != "menu"]
    after = [element for element in fresh.elements if not element.seen and element.kind != "menu"]
    return before == after


def _same_context(original: Snapshot, fresh: Snapshot) -> bool:
    if not original.binding or original.binding.window is None or not is_same_window(original, fresh):
        return False
    if not is_same_title(original, fresh) or original.dialog != fresh.dialog or original.scope != fresh.scope:
        return False
    if original.context_menu or fresh.context_menu or fresh.stats.get("error"):
        return False
    window = fresh.stats.get("window", {})
    if not isinstance(window, dict) or window.get("error"):
        return False
    return focus_matches(original, fresh) and selection_matches(original, fresh)


def focused_editor(action: Action, snapshot: Snapshot) -> bool:
    """Allow caret recognition only on the single editor that has the keyboard."""
    if action.verb not in ON_TEXT or action.start is not None:
        return False
    focused = [item for item in snapshot.elements if item.focused]
    if len(focused) != 1 or not _native_target(focused[0]) or not is_editable_text(focused[0]):
        return False

    return focused[0].id == action.target or (action.target is None and action.verb == "select_text")


def pressed_row(action: Action, snapshot: Snapshot) -> Element | None:
    """Identify a row explicitly pressed through its live accessibility handle."""
    if action.verb != "press" or action.target is None or action.start is not None:
        return None
    row = snapshot.get(action.target)
    if row is None or row.kind not in {"row", "cell"} or row.in_web or not _native_target(row):
        return None
    return row


def selected_only(row: Element, snapshot: Snapshot) -> bool:
    """Require exclusive selection of the pressed row without an active editor or dialog."""
    selected = selected_rows(snapshot)
    if len(selected) != 1 or snapshot.dialog or snapshot.context_menu or snapshot.scope:
        return False
    current = selected[0]
    if not _native_target(current) or not is_same_one(row, current) or row.frame != current.frame:
        return False
    if row.value != current.value:
        return False
    return all(not item.focused or item is current or item.kind in {"list", "table", "outline"}
               for item in snapshot.elements)
