from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, replace

from . import livename, strictness
from .actions import Action
from .binding import is_same_title
from .snapshot import Element, Snapshot

SELECTABLE_KINDS = frozenset({"row", "cell"})


@dataclass(frozen=True)
class Risk:
    kind: str
    what: str
    ask: str = ""
    app: str = ""


@dataclass(frozen=True)
class Approval:
    fingerprint: str
    kind: str


class Consent:
    def __init__(self) -> None:
        self._pending: Approval | None = None
        self._lock = threading.Lock()

    def clear(self) -> None:
        """Discard any unspent approval."""
        with self._lock:
            self._pending = None

    def grant(self, fingerprint: str, kind: str) -> None:
        """Replace the pending approval with this exact one."""
        with self._lock:
            self._pending = Approval(fingerprint, kind)

    def consume(self, fingerprint: str, kind: str) -> bool:
        """Spend a matching approval once and invalidate every mismatch."""
        with self._lock:
            approval, self._pending = self._pending, None

        return approval == Approval(fingerprint, kind)

    def pending(self) -> Approval | None:
        """Return the current approval if one is pending."""
        with self._lock:
            return self._pending


def _element_state(element: Element | None) -> tuple[object, ...]:
    if element is None:
        return ()

    frame = tuple(round(float(coordinate), 2) for coordinate in element.frame or ())
    return (
        element.id, element.role, element.kind, element.label, element.subrole, element.enabled,
        element.secure, element.focused, element.in_web, element.region, element.offscreen, frame,
        element.selected, element.href, element.seen,
    )


def _window(snapshot: Snapshot) -> tuple[object, ...]:
    application = snapshot.app
    return (
        application.get("name"), application.get("bundle_id"), application.get("pid"),
        snapshot.window, snapshot.dialog, snapshot.scope, snapshot.context_menu,
    )


def selected_rows(snapshot: Snapshot) -> list[Element]:
    """Find selected objects, excluding active tabs and checked controls."""
    return [element for element in snapshot.elements if element.selected and element.kind in SELECTABLE_KINDS]


def rows_an_erase_reaches(snapshot: Snapshot, editor: Element | None) -> list[Element]:
    """The selected objects an erase may take. While text of a page is being edited, only that text gets the keys."""
    is_in_text = editor is not None and editor.in_web

    return [row for row in selected_rows(snapshot) if row.focused or not is_in_text]


def _same_elements(before: list[Element], after: list[Element]) -> bool:
    if len(before) != len(after):
        return False

    return all(
        old.handle is not None and old.handle == new.handle and _is_same_state(old, new)
        for old, new in zip(before, after, strict=True)
    )


def _is_same_state(before: Element, after: Element) -> bool:
    """Whether a live element is as it was, whatever its number in the read is and whatever a figure of its name says."""
    if not strictness.is_strict() and livename.is_same_element_name(before, after):
        after = replace(after, id=before.id, label=before.label)

    return _element_state(before) == _element_state(after)


def has_same_title(original: Snapshot, current: Snapshot) -> bool:
    """Whether the window has the title it had, or shows the same page, whose title may tell a price or a count."""
    return original.window == current.window or not strictness.is_strict() and is_same_title(original, current)


def selection_matches(original: Snapshot, current: Snapshot) -> bool:
    """Compare selected objects across reads, including a previously empty selection."""
    return _same_elements(selected_rows(original), selected_rows(current))


def focus_matches(original: Snapshot, current: Snapshot) -> bool:
    """Require the same focused controls when a line depends on keyboard focus."""
    before = [element for element in original.elements if element.focused]
    after = [element for element in current.elements if element.focused]

    return _same_elements(before, after)


def deletion_state_matches(original: Snapshot, current: Snapshot) -> bool:
    """Check live identity as well as selection before delivering a destructive key.

    A window that only draws what is selected in it lists nothing to compare: it is enough that it is the same one.
    """
    if not original.app.get("pid") or original.binding != current.binding or not has_same_title(original, current):
        return False
    if _window(original) != _window(replace(current, window=original.window)):
        return False

    if not any(element.focused for element in original.elements) and not selected_rows(original):
        lists_rows = any(element.kind in SELECTABLE_KINDS for element in current.elements)
        return not (strictness.is_strict() or lists_rows)

    return selection_matches(original, current) and focus_matches(original, current)


def _identity(element: Element | None) -> tuple[object, ...]:
    if element is None:
        return ()

    return id(element.handle), _element_state(element)


def _binding(action: Action, snapshot: Snapshot) -> tuple[object, ...]:
    target = snapshot.get(action.target) if action.target is not None else None
    destination = snapshot.get(action.target2) if action.target2 is not None else None
    focus = tuple(_identity(element) for element in snapshot.elements if element.focused)
    selection = tuple(_identity(element) for element in selected_rows(snapshot))

    return _window(snapshot), id(snapshot.binding), _identity(target), _identity(destination), focus, selection


def action_fingerprint(action: Action, snap: Snapshot | None, risk: Risk,
                       clipboard_revision: int | None = None) -> str:
    """Bind one confirmation to the actual action, window, focus, selection and paste revision."""
    binding = _binding(action, snap) if snap is not None else ()
    payload = (action.line(), risk.kind, risk.what, risk.ask, binding)
    if clipboard_revision is not None:
        payload = (*payload, clipboard_revision)
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
