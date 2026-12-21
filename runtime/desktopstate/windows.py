from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field

from .dialogs import DialogState
from .observe import SnapshotStructure
from .schema import DesktopRevisions, WindowKey, normalize_window, window_key


@dataclass
class WindowTarget:
    epoch: int
    revisions: DesktopRevisions = field(default_factory=DesktopRevisions)
    observation: SnapshotStructure | None = None


@dataclass
class Process:
    pid: int
    epoch: int
    windows: WindowBook
    revisions: DesktopRevisions = field(default_factory=DesktopRevisions)
    observation: SnapshotStructure | None = None
    last_window: WindowKey | None = None
    dialogs: DialogState = field(default_factory=DialogState)


def requested_title(window: object, window_id: object | None) -> str | None:
    """Return the title a state request names, whatever identity form it uses."""
    if isinstance(window, WindowKey):
        return window.title
    return normalize_window(window)


def explicit_key(window: object, window_id: object | None) -> WindowKey | None:
    """Return the exact key a state request names, or None when it names only a title."""
    if isinstance(window, WindowKey):
        if window_id is None:
            return window if window.exact_id is not None else None
        return window_key(window.title, window_id)
    if window_id is None:
        return None
    return window_key(window, window_id)


class WindowBook:
    def __init__(self, maximum: int) -> None:
        self._maximum = maximum
        self._items: OrderedDict[WindowKey, WindowTarget] = OrderedDict()
        self._next_epoch = 1

    @property
    def items(self) -> OrderedDict[WindowKey, WindowTarget]:
        return self._items

    def __len__(self) -> int:
        return len(self._items)

    def target(self, key: WindowKey, *, create: bool) -> WindowTarget | None:
        """Return one window target, touching its recency and creating it when asked."""
        target = self._items.get(key)
        if target is not None:
            self._items.move_to_end(key)
            return target
        if not create:
            return None
        while len(self._items) >= self._maximum:
            self._items.popitem(last=False)
        target = WindowTarget(epoch=self._next_epoch)
        self._next_epoch += 1
        self._items[key] = target
        return target

    def matching_keys(self, window: object, window_id: object | None) -> list[WindowKey]:
        """Return the window keys a request resolves to without creating any."""
        if window is None and window_id is None:
            return []
        key = explicit_key(window, window_id)
        if key is not None:
            matched = key if key in self._items else self.exact_match(key)
            targets = [matched] if matched is not None else []
            unnamed = WindowKey(key.title)
            if unnamed in self._items:
                targets.append(unnamed)
            return targets
        title = requested_title(window, window_id)
        if title is None:
            return []
        return [name for name in self._items if name.title == title]

    def rekey(self, key: WindowKey | None) -> WindowKey | None:
        """Adopt a window under its new title when its exact identity is already tracked."""
        if key is None or key in self._items:
            return key
        old = self.exact_match(key)
        if old is None:
            return key
        self._items = OrderedDict(
            (key if name == old else name, target) for name, target in self._items.items()
        )
        return key

    def canonical(self, key: WindowKey | None) -> WindowKey | None:
        """Resolve a title-only key to the unique exact window it names, if any."""
        if key is None:
            return None
        if key.exact_id is None:
            matches = [name for name in self._items if name.title == key.title]
            if len(matches) == 1:
                return matches[0]
        return self.rekey(key)

    def exact_match(self, key: WindowKey) -> WindowKey | None:
        """Return the tracked window with the same exact identifier, when unambiguous."""
        if key.exact_id is None:
            return None
        matches = [name for name in self._items if name.exact_id == key.exact_id]
        return matches[0] if len(matches) == 1 else None

    def previous_observation(self, key: WindowKey | None,
                             fallback: SnapshotStructure | None) -> SnapshotStructure | None:
        if key is None:
            return fallback
        target = self._items.get(key)
        return None if target is None else target.observation

    def store_observation(self, key: WindowKey, structure: SnapshotStructure) -> None:
        target = self.target(key, create=True)
        if target is not None:
            target.observation = structure

    def snapshot(self) -> tuple[tuple[WindowKey, DesktopRevisions], ...]:
        return tuple((key, target.revisions) for key, target in self._items.items())
