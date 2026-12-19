from __future__ import annotations

from collections.abc import Iterator

from .actions import Action
from .snapshot import Element, Snapshot
from .consent import Risk
from .risklabels import is_protected, is_terminal, is_trash, label_risk, matches

ROW_GRIP_IN_POINTS = 70.0


def grip(element: Element) -> tuple[float, float]:
    """Locate the name in a native row, or the center of any other control."""
    if not element.frame:
        raise ValueError("no frame for a drag")

    left, top, width, height = element.frame
    native_row = element.kind in ("row", "cell") and not element.in_web
    offset = min(width / 2, ROW_GRIP_IN_POINTS) if native_row else width / 2
    return left + offset, top + height / 2


def _destinations(action: Action, source: Element, snapshot: Snapshot) -> Iterator[Element]:
    if action.target2 is not None:
        destination = snapshot.get(action.target2)
        if destination is not None:
            yield destination
        return

    if action.dx is None or action.dy is None or not source.frame:
        return

    start_x, start_y = grip(source)
    end_x, end_y = start_x + action.dx, start_y + action.dy
    for element in snapshot.elements:
        if element.frame is None or element.offscreen:
            continue

        left, top, width, height = element.frame
        if left <= end_x <= left + width and top <= end_y <= top + height:
            yield element


def _destination_risk(source: Element, destination: Element) -> Risk | None:
    label = destination.label
    if matches("installation_folders", label):
        return Risk("install", f"{source.label} → {label}")
    if is_trash(label):
        return Risk("delete", label)
    if is_terminal(destination):
        return Risk("terminal", label)
    if is_protected(destination):
        return Risk("credentials", label)

    kind = label_risk(label)
    if kind:
        return Risk(kind, label, ask="account" if kind == "credentials" else "")

    return None


def drop_risk(action: Action, source: Element, snapshot: Snapshot) -> Risk | None:
    """Judge every element under an offset or the selected drop destination."""
    for destination in _destinations(action, source, snapshot):
        risk = _destination_risk(source, destination)
        if risk:
            return risk

    return None


def offset_matches(action: Action, original: Snapshot, current: Snapshot) -> bool:
    """Require the same source and at least one same control under a relative drop."""
    source = original.get(action.target)
    latest = current.get(action.target)
    if source is None or latest is None or source.handle is None or source != latest:
        return False

    before = list(_destinations(action, source, original))
    after = list(_destinations(action, latest, current))

    return bool(before) and before == after and all(element.handle is not None for element in before)
