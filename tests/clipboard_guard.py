from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from runtime import host
from runtime.host import Host


class ClipboardGuard:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._text: str | None = None
        self._revision = 0

    def get(self) -> str | None:
        """Return the text held by the guarded clipboard."""
        with self._lock:
            return self._text

    def set(self, text: str) -> bool:
        """Replace the text held by the guarded clipboard."""
        with self._lock:
            self._text = text
            self._revision += 1
            return True

    def change_count(self) -> int | None:
        """Return a revision token that changes whenever the text is replaced."""
        with self._lock:
            return self._revision


def _current_mac_host() -> Host | None:
    try:
        active_host = host.current()
    except NotImplementedError:
        return None

    from runtime.host.mac import MacHost
    if isinstance(active_host, MacHost):
        return active_host

    return None


@contextmanager
def guarded_clipboard() -> Iterator[ClipboardGuard]:
    """Install a fake clipboard on the default Mac host for one test."""
    guard = ClipboardGuard()
    active_host = _current_mac_host()
    if active_host is None:
        yield guard
        return

    previous = active_host.clipboard
    active_host.clipboard = guard
    try:
        yield guard
    finally:
        active_host.clipboard = previous
