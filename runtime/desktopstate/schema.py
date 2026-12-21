from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from .enums import STRUCTURAL_KINDS, RevisionKind

if TYPE_CHECKING:
    from .store import DesktopState


def normalize_window(window: object) -> str | None:
    """Return a trimmed window title, or None when it is absent or not a string."""
    if not isinstance(window, str):
        return None

    stripped = window.strip()
    return stripped or None


@dataclass(frozen=True, slots=True)
class NotificationMetadata:
    role: str = ""
    subrole: str = ""
    window: str | None = None

    def __post_init__(self) -> None:
        role = self.role if isinstance(self.role, str) else ""
        subrole = self.subrole if isinstance(self.subrole, str) else ""
        object.__setattr__(self, "role", role.strip())
        object.__setattr__(self, "subrole", subrole.strip())
        object.__setattr__(self, "window", normalize_window(self.window))


@dataclass(frozen=True, slots=True)
class ObservedNotification:
    pid: int
    name: str
    at: float = 0.0
    metadata: NotificationMetadata = field(default_factory=NotificationMetadata)

    def __post_init__(self) -> None:
        if self.metadata is None:
            object.__setattr__(self, "metadata", NotificationMetadata())
        if not isinstance(self.name, str):
            object.__setattr__(self, "name", str(self.name))


@dataclass(frozen=True, slots=True)
class DesktopEvent:
    pid: int
    kind: RevisionKind
    window: str | None = None
    at: float = 0.0
    notification: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.pid, bool) or not isinstance(self.pid, int) or self.pid <= 0:
            raise ValueError("pid must be a positive integer")

        if not isinstance(self.kind, RevisionKind):
            raise ValueError("kind must be a RevisionKind")

        if self.window is not None and not isinstance(self.window, str):
            raise ValueError("window must be a string or None")

        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at):
            raise ValueError("at must be a finite number")

        if not isinstance(self.notification, str):
            raise ValueError("notification must be a string")

        object.__setattr__(self, "window", normalize_window(self.window))
        object.__setattr__(self, "at", float(self.at))


@dataclass(frozen=True, slots=True)
class DesktopRevisions:
    focus: int = 0
    window: int = 0
    geometry: int = 0
    content: int = 0
    dialog: int = 0
    visual: int = 0

    def bumped(self, kind: RevisionKind, amount: int = 1) -> DesktopRevisions:
        """Return these revisions with one kind advanced."""
        if not isinstance(kind, RevisionKind) or isinstance(amount, bool) or amount < 0:
            raise ValueError("invalid revision bump")

        return replace(self, **{kind.value: getattr(self, kind.value) + amount})

    def added(self, other: DesktopRevisions) -> DesktopRevisions:
        """Combine independent structural counters from a process and a window."""
        return DesktopRevisions(
            focus=self.focus + other.focus,
            window=self.window + other.window,
            geometry=self.geometry + other.geometry,
            content=self.content + other.content,
            dialog=self.dialog + other.dialog,
            visual=self.visual + other.visual,
        )

    def structural(self) -> tuple[int, int, int, int, int]:
        """Return the structural counters that invalidate screen evidence."""
        return tuple(getattr(self, kind.value) for kind in STRUCTURAL_KINDS)

    def count(self, kind: RevisionKind) -> int:
        """Return the current counter for one revision kind."""
        return getattr(self, kind.value)


@dataclass(frozen=True, slots=True)
class RevisionSnapshot:
    process: DesktopRevisions
    windows: tuple[tuple[str, DesktopRevisions], ...] = ()

    def combined(self, window: str | None) -> DesktopRevisions:
        """Return process revisions plus the revisions of one window."""
        if window is None:
            return self.process

        for name, revisions in self.windows:
            if name == window:
                return self.process.added(revisions)

        return self.process


@dataclass(frozen=True, slots=True)
class StructuralRevision:
    pid: int
    window: str | None
    revisions: DesktopRevisions
    process_epoch: int = 0
    target_epoch: int = 0

    def still_matches(self, state: DesktopState) -> bool:
        """Whether the state still has this target and structural revisions."""
        return state.delta_since(self).unchanged


@dataclass(frozen=True, slots=True)
class StructuralDelta:
    changed: tuple[RevisionKind, ...] = ()

    @property
    def unchanged(self) -> bool:
        """Whether no structural revision changed."""
        return not self.changed

    @property
    def is_stale(self) -> bool:
        """Whether the captured evidence is no longer current."""
        return bool(self.changed)

    def has(self, kind: RevisionKind) -> bool:
        """Whether one structural revision changed."""
        return kind in self.changed
