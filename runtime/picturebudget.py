from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from urllib.parse import urlsplit

import yaml

from vendor.opendive.mac.tree import MAX_TEXT

from . import privacy
from .snapshot import Snapshot
from .binding import Binding
from .fast import config
from .longtask import MOST_PICTURES


def always() -> bool:
    """Whether a picture is taken for every planner round, not only a window with no names."""
    return bool((config().get("look") or {}).get("always", False))


def strict() -> bool:
    """Whether private apps and sites and sensitive content block a capture.

    Off by default: the owner has suspended the gates so the planner always sees the window. The
    identity checks and the send-time recheck run in both modes.
    """
    return bool((config().get("look") or {}).get("strict", True))


@dataclass
class PictureBudget:
    limit: int = MOST_PICTURES
    taken: int = field(default=0, init=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        self.limit = max(0, self.limit)

    def has_room_for(self, limit: int) -> bool:
        """Raise this request's allowance to `limit` and say whether a capture is still possible."""
        with self._lock:
            self.limit = max(self.limit, max(0, limit))
            return self.taken < self.limit

    @property
    def remaining(self) -> int:
        """Return the number of captures still available."""
        return max(0, self.limit - self.taken)

    @property
    def is_spent(self) -> bool:
        """Whether no more captures can start."""
        return self.remaining == 0

    def count(self) -> bool:
        """Atomically reserve one capture, including the last available one."""
        with self._lock:
            if self.is_spent:
                return False

            self.taken += 1
            return True


@dataclass(frozen=True)
class PictureContext:
    pid: int
    bundle_id: str
    window: str
    binding: Binding
    contents: int

    @property
    def url(self) -> str:
        """Return the document address captured with its identity."""
        return self.binding.url


def _has_verified_document(snapshot: Snapshot, binding: Binding, bundle: str) -> bool:
    if binding.page is None:
        browsers = {name.lower() for name in config()["browser_bundles"]}
        return (not binding.path and binding.url == "" and bundle.lower() not in browsers
                and not any(element.in_web or element.role == "AXWebArea" for element in snapshot.elements))

    url = binding.url
    if not url or len(url) >= MAX_TEXT or any(character.isspace() for character in url):
        return False

    address = urlsplit(url)
    if address.scheme not in ("http", "https") or not address.hostname or address.username is not None:
        return False

    privacy.normalize("site", address.hostname)
    return address.port != 0 and address.netloc.lower() == address.hostname + (
        f":{address.port}" if address.port else ""
    )


def _contents(snapshot: Snapshot) -> int:
    controls = tuple(
        (element.role, element.kind, element.label, element.value, element.selected, tuple(element.frame or ()))
        for element in snapshot.elements if not element.seen and element.kind != "menu"
    )
    return hash((tuple(snapshot.texts), controls, snapshot.dialog))


def capture_context(snapshot: Snapshot) -> PictureContext | None:
    """Bind a complete read to its exact process, window and document.

    A private app or site and sensitive content block the capture only while `strict` is on; the
    exact process, window and document are verified in both modes.
    """
    try:
        app = snapshot.app or {}
        pid, bundle = app.get("pid"), app.get("bundle_id")
        binding = snapshot.binding
        if type(pid) is not int or pid <= 0 or not bundle or privacy.normalize("app", bundle) != bundle.lower():
            return None

        if not binding or binding.window is None or snapshot.scope or snapshot.context_menu:
            return None

        stats = snapshot.stats.get("window", {})
        if snapshot.stats.get("error") or any(stats.get(key) for key in ("error", "unread", "truncated")):
            return None

        if not _has_verified_document(snapshot, binding, bundle):
            return None

        if strict() and (privacy.is_private(binding.url, bundle) or privacy.has_sensitive_content(snapshot)):
            return None

        return PictureContext(pid, bundle, snapshot.window, binding, _contents(snapshot))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
        return None


def is_safe_to_capture(snapshot: Snapshot) -> bool:
    """Reject missing identity, incomplete reads and sensitive content."""
    return capture_context(snapshot) is not None


def recheck_before_sending(snapshot: Snapshot, before: PictureContext) -> bool:
    """Reapply privacy rules and compare exact identities on a fresh read."""
    return before is not None and capture_context(snapshot) == before
