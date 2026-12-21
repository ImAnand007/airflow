from __future__ import annotations

from .enums import STRUCTURAL_KINDS, RevisionKind
from .schema import DesktopRevisions, StructuralDelta, StructuralRevision


def structural_changes(before: DesktopRevisions, after: DesktopRevisions) -> tuple[RevisionKind, ...]:
    """Return the structural kinds whose counters differ."""
    return tuple(kind for kind in STRUCTURAL_KINDS
                 if before.count(kind) != after.count(kind))


def compare_structural(before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
    """Compare two structural captures of the same target and epochs."""
    if (before.pid != after.pid or before.window != after.window
            or before.process_epoch != after.process_epoch
            or before.target_epoch != after.target_epoch
            or before.window_key != after.window_key):
        return StructuralDelta(tuple(STRUCTURAL_KINDS))

    return StructuralDelta(structural_changes(before.revisions, after.revisions))
