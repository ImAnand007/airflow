from enum import StrEnum


class RevisionKind(StrEnum):
    FOCUS = "focus"
    WINDOW = "window"
    GEOMETRY = "geometry"
    CONTENT = "content"
    DIALOG = "dialog"
    VISUAL = "visual"


STRUCTURAL_KINDS: tuple[RevisionKind, ...] = (
    RevisionKind.FOCUS,
    RevisionKind.WINDOW,
    RevisionKind.GEOMETRY,
    RevisionKind.CONTENT,
    RevisionKind.DIALOG,
)
