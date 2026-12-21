from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..binding import MAX_TEXT
from .enums import STRUCTURAL_KINDS, RevisionKind

if TYPE_CHECKING:
    from .store import DesktopState


def normalize_window(window: object) -> str | None:
    """Match the title length and whitespace rules of a window read."""
    if not isinstance(window, str):
        return None

    return " ".join(window[:MAX_TEXT].split()) or None


def normalize_window_id(window_id: object) -> object | None:
    """Return a hashable exact window identifier, or None when it is unusable."""
    if window_id is None or isinstance(window_id, bool):
        return None
    if isinstance(window_id, str):
        stripped = window_id.strip()
        return stripped or None
    if isinstance(window_id, int):
        return window_id if window_id > 0 else None
    try:
        hash(window_id)
    except TypeError:
        return None
    return window_id


@dataclass(frozen=True, slots=True)
class WindowKey:
    title: str | None
    exact_id: object | None = None


def window_key(window: object, window_id: object | None = None) -> WindowKey | None:
    """Return the identity of a window from its title and optional exact identifier."""
    title = normalize_window(window)
    exact = normalize_window_id(window_id)
    if title is None and exact is None:
        return None
    return WindowKey(title, exact)


@dataclass(frozen=True, slots=True)
class NotificationMetadata:
    role: str = ""
    subrole: str = ""
    window: str | None = None
    window_id: object | None = None

    def __post_init__(self) -> None:
        role = self.role if isinstance(self.role, str) else ""
        subrole = self.subrole if isinstance(self.subrole, str) else ""
        object.__setattr__(self, "role", role.strip())
        object.__setattr__(self, "subrole", subrole.strip())
        object.__setattr__(self, "window", normalize_window(self.window))
        object.__setattr__(self, "window_id", normalize_window_id(self.window_id))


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
    window_id: object | None = None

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
        object.__setattr__(self, "window_id", normalize_window_id(self.window_id))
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
    windows: tuple[tuple[WindowKey | str, DesktopRevisions], ...] = ()

    def combined(self, window: object) -> DesktopRevisions:
        """Return process revisions plus the revisions of one window."""
        if window is None:
            return self.process
        if isinstance(window, WindowKey) and window.exact_id is not None:
            return self._combined_exact(window)
        title = window.title if isinstance(window, WindowKey) else normalize_window(window)
        if title is None:
            return self.process
        selected = DesktopRevisions()
        matched = False
        for name, revisions in self.windows:
            name_title = name.title if isinstance(name, WindowKey) else normalize_window(name)
            if name_title == title:
                selected = selected.added(revisions)
                matched = True

        return self.process.added(selected) if matched else self.process

    def _combined_exact(self, window: WindowKey) -> DesktopRevisions:
        selected = DesktopRevisions()
        matched = False
        for name, revisions in self.windows:
            if name == WindowKey(window.title) or (isinstance(name, WindowKey) and name.exact_id == window.exact_id):
                selected = selected.added(revisions)
                matched = True

        return self.process.added(selected) if matched else self.process


@dataclass(frozen=True, slots=True)
class StructuralRevision:
    pid: int
    window: str | None
    revisions: DesktopRevisions
    process_epoch: int = 0
    target_epoch: int = 0
    window_key: WindowKey | None = None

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
