from __future__ import annotations

from .actions import Action
from .snapshot import Element, Snapshot
from .revision import is_same_one


FIELD_KINDS = {"textfield", "textarea", "searchfield", "combobox", "securefield"}
UNVERIFIABLE_COMMAND_KEYS = {"l", "f", "n", "t"}
STALE_CHAIN = "the destination changed before the next action"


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
