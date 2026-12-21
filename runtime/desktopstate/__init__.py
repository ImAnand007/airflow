from .classify import classify_notification, classify_observation
from .compare import compare_structural
from .enums import STRUCTURAL_KINDS, RevisionKind
from .schema import (
    DesktopEvent,
    DesktopRevisions,
    NotificationMetadata,
    ObservedNotification,
    RevisionSnapshot,
    StructuralDelta,
    StructuralRevision,
    normalize_window,
)
from .store import DesktopState
from .tracker import RevisionTracker

__all__ = [
    "DesktopEvent",
    "DesktopRevisions",
    "DesktopState",
    "NotificationMetadata",
    "ObservedNotification",
    "RevisionKind",
    "RevisionSnapshot",
    "RevisionTracker",
    "STRUCTURAL_KINDS",
    "StructuralDelta",
    "StructuralRevision",
    "classify_notification",
    "classify_observation",
    "compare_structural",
    "normalize_window",
]
