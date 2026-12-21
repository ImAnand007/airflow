from __future__ import annotations

from dataclasses import dataclass

from .enums import STRUCTURAL_KINDS, RevisionKind
from .schema import normalize_window

DIALOG_ROLES = frozenset({"AXSheet", "AXDialog"})
DIALOG_SUBROLES = frozenset({"AXDialog", "AXSystemDialog", "AXSheet"})
VISUAL_ROLES = frozenset({
    "AXProgressIndicator",
    "AXBusyIndicator",
    "AXActivityIndicator",
    "AXLevelIndicator",
})
VISUAL_NAMES = frozenset({"AXAnimationChanged", "AXAnimationComplete"})
DIALOG_NAMES = frozenset({
    "AXSheetCreated",
    "AXDialogCreated",
    "AXSheetClosed",
    "AXDialogClosed",
})
FOCUS_NAMES = frozenset({
    "AXFocusedUIElementChanged",
    "AXFocusedWindowChanged",
    "AXMainWindowChanged",
    "AXFocusedElementChanged",
})
WINDOW_NAMES = frozenset({
    "AXWindowCreated",
    "AXWindowDestroyed",
    "AXTitleChanged",
    "AXWindowMiniaturized",
    "AXWindowDeminiaturized",
})
GEOMETRY_NAMES = frozenset({
    "AXWindowMoved",
    "AXWindowResized",
    "AXFrameChanged",
    "AXPositionChanged",
    "AXSizeChanged",
})
CONTENT_NAMES = frozenset({
    "AXLoadComplete",
    "AXLayoutComplete",
    "AXLayoutChanged",
    "AXValueChanged",
    "AXCreated",
    "AXUIElementDestroyed",
    "AXSelectedChildrenChanged",
    "AXSelectedRowsChanged",
    "AXSelectedColumnsChanged",
    "AXSelectedTextChanged",
    "AXSelectionChanged",
})
PROCESS_SCOPED_NAMES = frozenset({
    "AXFocusedWindowChanged",
    "AXMainWindowChanged",
    "AXWindowCreated",
    "AXWindowDestroyed",
    "AXTitleChanged",
    "AXWindowMiniaturized",
    "AXWindowDeminiaturized",
})
PROCESS_SCOPED_KINDS = frozenset({RevisionKind.WINDOW, RevisionKind.DIALOG})


@dataclass(frozen=True, slots=True)
class Classification:
    kind: RevisionKind
    window: str | None = None


def classify_notification(notification: str, metadata: object | None = None) -> RevisionKind:
    """Classify one accessibility notification into its independent revision kind."""
    return classify_observation(notification, metadata).kind


def classify_observation(notification: str, metadata: object | None = None) -> Classification:
    """Classify a notification and decide whether it applies to the app or one window."""
    name = notification if isinstance(notification, str) else ""
    role = _metadata_text(metadata, "role")
    subrole = _metadata_text(metadata, "subrole")
    window = normalize_window(getattr(metadata, "window", None))
    is_dialog = role in DIALOG_ROLES or subrole in DIALOG_SUBROLES
    kind = _kind_for(name, role, is_dialog)
    process_scoped = kind in PROCESS_SCOPED_KINDS or name in PROCESS_SCOPED_NAMES
    target_window = None if process_scoped else window

    return Classification(kind, target_window)


def _kind_for(name: str, role: str, is_dialog: bool) -> RevisionKind:
    if name in VISUAL_NAMES:
        return RevisionKind.VISUAL
    if name in DIALOG_NAMES:
        return RevisionKind.DIALOG
    if name in ("AXUIElementDestroyed", "AXCreated"):
        if is_dialog:
            return RevisionKind.DIALOG
        if role == "AXWindow":
            return RevisionKind.WINDOW
        return RevisionKind.CONTENT
    if name == "AXWindowCreated":
        return RevisionKind.DIALOG if is_dialog else RevisionKind.WINDOW
    if name in FOCUS_NAMES:
        return RevisionKind.FOCUS
    if name in GEOMETRY_NAMES:
        return RevisionKind.GEOMETRY
    if name in WINDOW_NAMES:
        return RevisionKind.WINDOW
    if role in VISUAL_ROLES:
        return RevisionKind.VISUAL
    if name in CONTENT_NAMES:
        return RevisionKind.CONTENT

    return RevisionKind.CONTENT


def _metadata_text(metadata: object | None, name: str) -> str:
    value = getattr(metadata, name, "")
    return value if isinstance(value, str) else ""


def structural_order(kinds: set[RevisionKind]) -> tuple[RevisionKind, ...]:
    """Return the selected kinds in the repository's structural order."""
    return tuple(kind for kind in STRUCTURAL_KINDS if kind in kinds)
