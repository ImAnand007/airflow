from __future__ import annotations

from typing import TYPE_CHECKING

from . import target as command_target
from .actions import Action
from .revision import is_same_one
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND

if TYPE_CHECKING:
    from .session_types import Report


FIELD_KINDS = {"textfield", "textarea", "searchfield", "combobox", "securefield"}
UNVERIFIABLE_COMMAND_KEYS = {"l", "f", "n", "t"}
STALE_CHAIN = "the destination changed before the next action"


def repeat_key(action: Action, label: str | None) -> tuple:
    """Identify a line for the repeat guard: its verb, what it touches and what it does there."""
    return (action.verb, label, action.text, action.shape, action.start, action.end, action.dx, action.dy,
            action.target2)


def ends_for_closed_window(report: Report) -> bool:
    """Stop before a read could escape the closed target window."""
    if not command_target.window_closed():
        return False

    report.stopped, report.error = True, command_target.WINDOW_CLOSED
    return True


def unexpected_change(before: Snapshot | None, after: Snapshot | None) -> bool:
    """Whether the screen changed in a way the action that ran does not explain."""
    if before is None or after is None:
        return False
    if (after.dialog, after.context_menu, after.scope) != (before.dialog, before.context_menu, before.scope):
        return True
    if any(before.app.get(key) != after.app.get(key) for key in ("pid", "bundle_id")):
        return True
    if before.window != after.window:
        return True

    return before.binding is not None and before.binding != after.binding


def can_chain_points(before: Snapshot, after: Snapshot, action: Action) -> bool:
    """Check a point line on the surface it was planned on, after its own stroke changed the picture."""
    if action.target is None or action.start is None:
        return False
    if after.dialog or after.context_menu or before.scope != after.scope:
        return False
    if any(before.app.get(key) != after.app.get(key) for key in ("pid", "bundle_id")):
        return False
    if before.binding is None or before.binding != after.binding:
        return False
    if before.window != after.window:
        return False

    return _same_surface(before, after, action.target) and _same_drop(before, after, action.target2)


def _same_surface(before: Snapshot, after: Snapshot, identifier: int) -> bool:
    first, second = before.get(identifier), after.get(identifier)
    if first is None or second is None or first.kind != SURFACE_KIND:
        return False

    return _same_control(first, second) and first.frame == second.frame


def _same_drop(before: Snapshot, after: Snapshot, identifier: int | None) -> bool:
    if identifier is None:
        return True

    first, second = before.get(identifier), after.get(identifier)

    return first is not None and second is not None and _same_control(first, second)


def _same_control(before: Element, after: Element) -> bool:
    if before.handle is not None:
        return before.handle == after.handle

    return is_same_one(before, after)


def _has_expected_focus(before: Snapshot, after: Snapshot, action: Action) -> bool:
    previous = next((element for element in before.elements if element.focused), None)
    current = next((element for element in after.elements if element.focused), None)
    target = before.get(action.target) if action.target is not None else None

    if target and action.verb in {"press", "focus", "type", "paste"}:
        has_target_focus = current is not None and _same_control(target, current)
        if has_target_focus or action.verb == "focus" or target.kind in FIELD_KINDS:
            return has_target_focus

    if previous is None or current is None:
        return previous is current

    return _same_control(previous, current)


def _has_unverified_destination(action: Action) -> bool:
    if action.verb != "key":
        return action.verb in {"open_path", "tab", "back", "forward"}

    parts = [part for part in (action.text or "").split("+") if part]
    if not parts or parts[-1] == "tab":
        return True

    return parts[-1] in UNVERIFIABLE_COMMAND_KEYS and bool({"cmd", "command"}.intersection(parts[:-1]))


def _is_requested_page(before: Snapshot, after: Snapshot, action: Action) -> bool:
    if after.binding is None or after.binding.page is None or after.binding.url != action.text:
        return False
    if before.binding is None:
        return False
    if before.binding.page is None:
        return True
    if before.app.get("pid") != after.app.get("pid") or before.binding.window != after.binding.window:
        return False

    if before.binding.url == action.text and before.binding.page != after.binding.page:
        return False

    return _has_expected_focus(before, after, action)


def can_chain(before: Snapshot, after: Snapshot, action: Action) -> bool:
    """Check the destination of a queued line against the last successful action."""
    if not after.app.get("pid") or after.binding is None or after.binding.window is None:
        return False
    if _has_unverified_destination(action):
        return False

    if action.verb == "open_app":
        if after.dialog or after.scope or after.context_menu:
            return False
        if action.text and action.text.startswith("/"):
            return action.text == after.app.get("path")

        name = (action.text or "").casefold()
        return bool(name) and name in {str(after.app.get(key, "")).casefold() for key in ("name", "bundle_id")}

    if before.binding is None or before.binding.window is None:
        return False
    if before.scope != after.scope or before.dialog != after.dialog or before.context_menu != after.context_menu:
        return False
    if action.verb == "open_url":
        return _is_requested_page(before, after, action)

    if any(before.app.get(key) != after.app.get(key) for key in ("pid", "bundle_id")):
        return False
    if before.binding != after.binding:
        return False

    return _has_expected_focus(before, after, action)
