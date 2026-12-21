from __future__ import annotations

from ..actions import Action
from ..axtree import VALUE_LIMIT
from ..controlaction import is_editable_text
from ..ground import is_frame
from ..revision import is_same_one, is_same_window
from ..safety import classify
from ..snapshot import Element, Snapshot
from . import submit
from .schema import Region


def focused_textarea(snapshot: Snapshot) -> Element | None:
    """Return the sole explicitly focused readable native textarea, or None."""
    if not _is_plain_window(snapshot):
        return None
    focused = [element for element in snapshot.elements if element.focused]
    if len(focused) != 1:
        return None
    element = focused[0]
    if not is_native_textarea(element):
        return None

    return element


def is_native_textarea(element: Element) -> bool:
    """Whether the element is a readable, editable native textarea with a live handle."""
    if element.kind != "textarea" or element.role != "AXTextArea":
        return False
    if element.in_web or element.seen or element.secure or element.offscreen:
        return False
    if not element.enabled or element.handle is None or not is_frame(element.frame):
        return False
    if not is_editable_text(element):
        return False

    return isinstance(element.value, str) and len(element.value) < VALUE_LIMIT


def _is_plain_window(snapshot: Snapshot) -> bool:
    if snapshot.dialog or snapshot.scope or snapshot.context_menu:
        return False
    if snapshot.binding is None or snapshot.binding.window is None or snapshot.binding.page is not None:
        return False
    stats = snapshot.stats if isinstance(snapshot.stats, dict) else {}
    window = stats.get("window", {})
    if stats.get("error") or (isinstance(window, dict) and window.get("error")):
        return False

    return not any(element.in_web or element.role == "AXWebArea" for element in snapshot.elements)


def region_of(element: Element) -> Region | None:
    """Return the frame of a native editor as a watched region."""
    if not is_frame(element.frame):
        return None
    x, y, width, height = element.frame

    return float(x), float(y), float(width), float(height)


def is_select_all(action: Action) -> bool:
    """Match only the bare select all action."""
    return (action.verb == "select" and action.text == "all" and action.target is None
            and action.target2 is None and action.start is None and action.shape is None)


def _is_focus_of(action: Action, snapshot: Snapshot, element: Element) -> bool:
    if action.verb != "focus" or action.text is not None or action.shape is not None:
        return False
    if action.target is None or action.start is not None or action.target2 is not None:
        return False
    if isinstance(action.target, bool) or not isinstance(action.target, int) or action.target < 0:
        return False

    return snapshot.get(action.target) == element


def follow_up(action: Action, snapshot: Snapshot) -> Element | None:
    """Return the native textarea a follow-up action explicitly names, or None."""
    element = focused_textarea(snapshot)
    if element is None:
        return None
    if submit.is_enter(action) and action.target is None and action.target2 is None and action.start is None:
        return element
    if is_select_all(action):
        return element
    if _is_focus_of(action, snapshot, element):
        return element

    return None


def names_textarea(action: Action, snapshot: Snapshot) -> bool:
    """Whether a follow-up-shaped action refers to a native textarea control."""
    if submit.is_enter(action) or is_select_all(action):
        focused = [element for element in snapshot.elements if element.focused]
        return len(focused) == 1 and focused[0].kind == "textarea"
    if action.verb != "focus" or action.target is None:
        return False
    if isinstance(action.target, bool) or not isinstance(action.target, int) or action.target < 0:
        return False
    element = snapshot.get(action.target)

    return element is not None and element.kind == "textarea"


def matches(action: Action, original: Snapshot, fresh: Snapshot) -> bool | None:
    """Check whether a native editor follow-up keeps the same editor on a fresh read."""
    element = follow_up(action, original)
    if element is None:
        return None
    current = focused_textarea(fresh)
    if current is None or not _same_identity(original, fresh, element, current):
        return False
    if element.value != current.value:
        return False
    if _is_focus_of(action, original, element) and fresh.get(action.target) != current:
        return False

    return classify(action, original) == classify(action, fresh)


def edit_matches(action: Action, previous: Snapshot, fresh: Snapshot) -> bool | None:
    """Check the readback of an explicit type into a native textarea, or None for other steps."""
    if action.verb != "type" or action.target is None or action.target2 is not None or action.start is not None:
        return None
    if isinstance(action.target, bool) or not isinstance(action.target, int) or action.target < 0:
        return None
    target = previous.get(action.target)
    if target is None or target.kind != "textarea":
        return None
    element = focused_textarea(previous)
    if element is None or target != element:
        return False
    if not isinstance(action.text, str) or not action.text:
        return False
    current = focused_textarea(fresh)
    if current is None or fresh.get(action.target) != current:
        return False
    if not _same_identity(previous, fresh, element, current):
        return False
    if classify(action, previous) != classify(action, fresh):
        return False
    if not isinstance(element.value, str) or not isinstance(current.value, str):
        return False

    return _inserts_exactly(element.value, current.value, action.text)


def _same_identity(original: Snapshot, fresh: Snapshot, element: Element, current: Element) -> bool:
    if not is_same_window(original, fresh) or original.window != fresh.window:
        return False
    if not is_same_one(element, current):
        return False
    if element.frame != current.frame or not is_frame(element.frame) or not is_frame(current.frame):
        return False
    if element.handle is None or current.handle is None or element.handle != current.handle:
        return False

    return element.focused and current.focused


def _inserts_exactly(previous: str, current: str, inserted: str) -> bool:
    if len(current) != len(previous) + len(inserted):
        return False
    end_of_prefix = len(previous) + 1

    return any(
        current[:start] == previous[:start]
        and current[start:start + len(inserted)] == inserted
        and current[start + len(inserted):] == previous[start:]
        for start in range(end_of_prefix)
    )
