from __future__ import annotations

from typing import Protocol

from . import copyguard
from . import target as command_target
from .actions import Action
from .result import FAILED, Result
from .snapshot import Element, Snapshot

SEEN_COPY_REFUSAL = "a copy or cut control read from the pixels has no accessibility handle"


class CopyHost(Protocol):
    dry_run: bool
    reader: object

    def _secure(self) -> bool: ...

    def _live_attrs(self, handle: object, names: list[str] | None = None) -> dict[str, object]: ...

    def _copy_live_refused(self, element: Element | None, snapshot: Snapshot | None) -> bool: ...

    def _copy_handle_refused(self, handle: object) -> bool: ...


def is_explicit_copy(action: Action, element: Element | None, snapshot: Snapshot | None) -> bool:
    """Whether an element action activates an explicit Copy or Cut control."""
    if action.verb not in ("press", "open"):
        return False

    return copyguard.is_copy_action(action, element, snapshot)


def copy_refused(host: CopyHost, action: Action, element: Element | None,
                 snapshot: Snapshot | None) -> Result | None:
    """Refuse any copy that could take text from a secure or credential field."""
    if host.dry_run or not copyguard.is_copy_action(action, element, snapshot):
        return None
    if copyguard.is_literal_copy(action):
        return None
    if host._secure() or copyguard.has_protected_focus(snapshot, element):
        return Result(FAILED, action.line(), copyguard.COPY_REFUSAL)
    if host._copy_live_refused(element, snapshot):
        return Result(FAILED, action.line(), copyguard.COPY_REFUSAL)

    return None


def live_refused(host: CopyHost, element: Element | None, snapshot: Snapshot | None) -> bool:
    """Whether the live target or focused input is protected or cannot be read."""
    handles = [element.handle] if element is not None and element.handle is not None else []
    if snapshot is not None:
        handles.extend(item.handle for item in snapshot.elements if item.focused and item.handle is not None)
    for owner in copyguard.context_menu_owner_handles(snapshot, element):
        if owner is None:
            return True
        handles.append(owner)

    readable, focused = _focused_handle(host.reader, snapshot)
    if not readable:
        return True
    if focused is not None:
        handles.append(focused)

    return any(host._copy_handle_refused(handle) for handle in handles)


def _focused_handle(reader: object, snapshot: Snapshot | None) -> tuple[bool, object | None]:
    pinned = command_target.current()
    pid = pinned.pid if pinned is not None and command_target.is_enabled() else None
    if pid is None and snapshot is not None and (snapshot.app or {}).get("pid"):
        pid = int(snapshot.app["pid"])
    if pid is None:
        front = getattr(reader, "front", None)
        try:
            pid = int((front() or {}).get("pid") or 0) if callable(front) else None
        except Exception:  # noqa: BLE001  an unreadable front may be a secure field
            return False, None
    ax = getattr(reader, "ax", None)
    app_element, attr_raw = getattr(ax, "app_element", None), getattr(ax, "attr_raw", None)
    if pid is None or not callable(app_element) or not callable(attr_raw):
        return True, None
    try:
        return True, attr_raw(app_element(pid), "AXFocusedUIElement")
    except Exception:  # noqa: BLE001  an unreadable focus may be a secure field
        return False, None


def handle_refused(host: CopyHost, handle: object) -> bool:
    """Whether the live element is protected or its attributes cannot be read."""
    raw = host._live_attrs(handle)

    return not raw or copyguard.is_protected_attributes(raw)
