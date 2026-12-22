from __future__ import annotations

from runtime.actions import Action
from runtime.binding import is_same_title
from runtime.ground import is_finite, is_frame
from runtime.revision import focus_matches, is_same_one, is_same_window, names_element, selection_matches
from runtime.snapshot import Element, Snapshot
from runtime.surface import SURFACE_KIND

FRAME_SIZE = 4
NOT_ANSWERING = "cannot complete"            # what the reader adds when the app did not answer at all
SURFACE_VERBS = frozenset({"press", "menu", "open", "drag"})


def is_current_target(action: Action, planned: Snapshot, fresh: Snapshot) -> bool:
    """Whether an action resolved on a planned read still names the same target on a fresh read.

    Args:
        action: The action line about to be dispatched.
        planned: The read the target was resolved on.
        fresh: The fresh read taken before dispatch.

    Returns:
        True only when the same window, document, context and targets are still in place.
    """
    if planned is None or fresh is None:
        return False
    if not _is_valid_read(planned) or not _is_valid_read(fresh):
        return False
    if not _has_same_place(planned, fresh):
        return False
    if not _has_same_binding_or_proof(action, planned, fresh):
        return False
    if planned is not fresh and not selection_matches(planned, fresh):
        return False

    if not names_element(action):
        return planned is fresh or focus_matches(planned, fresh)

    return _are_endpoints_current(action, planned, fresh)


def _is_valid_read(snapshot: Snapshot) -> bool:
    if not isinstance(snapshot.app, dict) or not isinstance(snapshot.stats, dict):
        return False
    if _has_read_error(snapshot):
        return False

    pid = snapshot.app.get("pid")
    bundle_id = snapshot.app.get("bundle_id")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False

    return isinstance(bundle_id, str) and bool(bundle_id)


def _has_read_error(snapshot: Snapshot) -> bool:
    parts = [part for key in ("window", "menu") if (part := snapshot.stats.get(key)) is not None]
    if snapshot.stats.get("error") or not all(isinstance(part, dict) for part in parts):
        return True

    failed = [str(part["error"]) for part in parts if part.get("error")]
    has_only_no_window = snapshot.is_windowless and len(failed) == 1 and NOT_ANSWERING not in failed[0]

    return bool(failed) and not has_only_no_window


def _has_same_place(planned: Snapshot, fresh: Snapshot) -> bool:
    if not is_same_window(planned, fresh):
        return False

    return (
        is_same_title(planned, fresh)
        and planned.dialog == fresh.dialog
        and planned.context_menu == fresh.context_menu
        and planned.scope == fresh.scope
    )


def _has_same_binding_or_proof(action: Action, planned: Snapshot, fresh: Snapshot) -> bool:
    if _is_bound(planned) and _is_bound(fresh):
        return True
    if planned is fresh:
        return True

    return _has_handle_proof(action, planned, fresh)


def _is_bound(snapshot: Snapshot) -> bool:
    return snapshot.binding is not None and snapshot.binding.window is not None


def _has_handle_proof(action: Action, planned: Snapshot, fresh: Snapshot) -> bool:
    identifiers = _endpoint_ids(action)
    if identifiers:
        return all(_same_live_handle(planned.get(identifier), fresh.get(identifier))
                   for identifier in identifiers)

    before = [element for element in planned.elements if element.focused]
    after = [element for element in fresh.elements if element.focused]
    if len(before) != len(after) or not before:
        return False

    return all(_same_live_handle(old, new) and old.id == new.id
               for old, new in zip(before, after, strict=True))


def _same_live_handle(before: Element | None, after: Element | None) -> bool:
    if before is None or after is None or before.handle is None or after.handle is None:
        return False

    return before.handle == after.handle


def _endpoint_ids(action: Action) -> tuple[int, ...]:
    return tuple(identifier for identifier in (action.target, action.target2) if identifier is not None)


def _are_endpoints_current(action: Action, planned: Snapshot, fresh: Snapshot) -> bool:
    for identifier in _endpoint_ids(action):
        before = planned.get(identifier)
        after = fresh.get(identifier)
        if before is None or after is None:
            return False
        if not _is_same_endpoint(action, before, after):
            return False

    return True


def _is_same_endpoint(action: Action, before: Element, after: Element) -> bool:
    if before is after:
        return _is_usable_same_endpoint(action, before)
    if not is_same_one(before, after):
        return False
    if before.subrole != after.subrole or before.seen != after.seen:
        return False

    has_point = action.start is not None or action.end is not None
    needs_usable_frame = has_point or before.handle is None or after.handle is None
    if not _same_frame(before.frame, after.frame, needs_usable_frame):
        return False
    if action.verb == "press" and (before.selected, before.marked) != (after.selected, after.marked):
        return False

    return _is_allowed_surface_use(action, before)


def _is_usable_same_endpoint(action: Action, element: Element) -> bool:
    if not _is_allowed_surface_use(action, element):
        return False
    if action.start is None and action.end is None:
        return True

    return is_frame(element.frame)


def _is_allowed_surface_use(action: Action, element: Element) -> bool:
    if element.kind != SURFACE_KIND or action.verb not in SURFACE_VERBS:
        return True

    return action.start is not None


def _same_frame(before: object, after: object, requires_usable: bool) -> bool:
    if before is None or after is None:
        return not requires_usable and before is None and after is None
    if not isinstance(before, (list, tuple)) or not isinstance(after, (list, tuple)):
        return False
    if len(before) != FRAME_SIZE or len(after) != FRAME_SIZE:
        return False
    if requires_usable and not (is_frame(before) and is_frame(after)):
        return False

    return all(_same_coordinate(left, right) for left, right in zip(before, after, strict=True))


def _same_coordinate(left: object, right: object) -> bool:
    return is_finite(left) and is_finite(right) and float(left) == float(right)
