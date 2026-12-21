from __future__ import annotations

from typing import TYPE_CHECKING

from . import target as command_target
from .actions import Action
from .revision import is_same_one
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND

if TYPE_CHECKING:
    from .session_types import Report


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


def follows(before: Snapshot, fresh: Snapshot, action: Action) -> bool:
    """Whether a line that names no element id may run on this fresh read after `action`."""
    if action.verb == "open_app":
        return _opened_app(fresh, action.text)
    if action.verb == "open_url":
        return _opened_page(fresh, action.text)
    if action.verb == "open_path":
        return not _same_app(before, fresh)

    return _same_app(before, fresh)


def _same_app(before: Snapshot, fresh: Snapshot) -> bool:
    if not fresh.app.get("pid"):
        return False

    return (before.app.get("pid"), before.app.get("bundle_id")) == (fresh.app.get("pid"), fresh.app.get("bundle_id"))


def _opened_app(fresh: Snapshot, text: str | None) -> bool:
    if not fresh.app.get("pid"):
        return False

    wanted = (text or "").strip()
    if not wanted:
        return False
    if wanted.startswith("/"):
        return wanted == fresh.app.get("path")

    name = wanted.casefold()

    return name in {str(fresh.app.get(key, "")).casefold() for key in ("name", "bundle_id")}


def _opened_page(fresh: Snapshot, text: str | None) -> bool:
    return fresh.binding is not None and fresh.binding.url == text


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
