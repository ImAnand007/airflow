from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence

from .schema import WindowKey
from .windows import explicit_key, requested_title


def resolve_key(key: WindowKey, structural_keys: Sequence[WindowKey]) -> WindowKey:
    """Return the tracked structural key for the same window, when unambiguous."""
    if key in structural_keys:
        return key
    if key.exact_id is None:
        return key
    matches = [name for name in structural_keys if name.exact_id == key.exact_id]
    return matches[0] if len(matches) == 1 else key


class VisualCounts:
    def __init__(self, maximum_entries: int) -> None:
        self._maximum = max(1, maximum_entries)
        self._counts: OrderedDict[tuple[int, WindowKey | None], int] = OrderedDict()

    def _stored_key(self, pid: int, key: WindowKey | None) -> WindowKey | None:
        if key is None or key.exact_id is None or (pid, key) in self._counts:
            return key
        return next((stored for owner, stored in self._counts if owner == pid and stored is not None
                     and stored.exact_id == key.exact_id), key)

    def bump(self, pid: int, key: WindowKey | None) -> None:
        """Advance the visual counter for one process target without creating it."""
        previous = self._stored_key(pid, key)
        current = self._counts.pop((pid, previous), 0) + 1
        self._counts[pid, key] = current
        while len(self._counts) > self._maximum:
            self._counts.popitem(last=False)

    def total(self, pid: int, key: WindowKey | None) -> int:
        """Return the visual counter for one exact process target."""
        return self._counts.get((pid, self._stored_key(pid, key)), 0)

    def process_total(self, pid: int) -> int:
        """Return the visual counter shared by every window of one process."""
        return self.total(pid, None)

    def exact_total(self, pid: int, key: WindowKey) -> int:
        """Return the process and window visual counters for one exact identity."""
        return self.process_total(pid) + self.total(pid, key)

    def for_title(self, pid: int, title: str, structural_keys: Sequence[WindowKey]) -> int:
        """Return the process and window visual counters matching a title."""
        total = self.process_total(pid)
        known = {self._stored_key(pid, key) for key in structural_keys}
        for key in structural_keys:
            total += self.total(pid, key)
        for (entry_pid, entry_key), count in self._counts.items():
            if entry_pid != pid or entry_key is None or entry_key in known:
                continue
            if entry_key.title == title:
                total += count
        return total

    def count_for(self, pid: int, window: object, window_id: object | None,
                  structural_keys: Sequence[WindowKey]) -> int:
        """Return the visual counter a state request names."""
        if window is None and window_id is None:
            return self.process_total(pid)
        exact = explicit_key(window, window_id)
        if exact is not None:
            return self.exact_total(pid, resolve_key(exact, structural_keys))
        title = requested_title(window, window_id)
        if title is None:
            return self.process_total(pid)
        return self.for_title(pid, title, structural_keys)

    def key_for(self, window: object, window_id: object | None,
                structural_keys: Sequence[WindowKey]) -> WindowKey | None:
        """Return the canonical visual key a change names, without creating a target."""
        if window is None and window_id is None:
            return None
        exact = explicit_key(window, window_id)
        if exact is not None:
            return resolve_key(exact, structural_keys)
        title = requested_title(window, window_id)
        if title is None:
            return None
        matches = [key for key in structural_keys if key.title == title]
        if len(matches) == 1:
            return matches[0]
        return WindowKey(title, None)

    def forget(self, pid: int | None = None) -> None:
        """Drop one process's visual counters, or every counter."""
        if pid is None:
            self._counts.clear()
            return
        for token in [token for token in self._counts if token[0] == pid]:
            self._counts.pop(token, None)
