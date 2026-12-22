from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from urllib.parse import urlsplit

import yaml

from . import environment, privacy
from .snapshot import Snapshot
from .binding import Binding
from .fast import config
from .longtask import MOST_PICTURES
from .scope import SHEET


def is_enabled() -> bool:
    """Whether a picture may be taken: the environment for one run, else the person's saved
    choice, else the shipped setting (data/fast.yaml: look.enabled)."""
    asked = environment.variable("LOOK")
    if asked is not None:
        return asked == "1"

    from . import preferences

    return preferences.look(bool((config().get("look") or {}).get("enabled", False)))


def always() -> bool:
    """Whether a picture is taken for every planner round, not only a window with no names.

    An every-turn picture needs the consent to look at all, so the environment that turns looking
    off for one run wins. The person's saved choice wins over `data/fast.yaml: look.always` and is
    read at each call, so a change applies to the next turn.
    """
    if not is_enabled():
        return False

    from . import preferences

    saved = preferences.current().look_always
    if saved is not None:
        return saved

    return bool((config().get("look") or {}).get("always", False))


def strict() -> bool:
    """Whether sensitive content blocks a capture.

    Off by default: the owner has suspended the gates so the planner always sees the window. The
    identity checks and the send-time recheck run in both modes. The person's saved choice wins
    over `data/fast.yaml: look.strict`.
    """
    from . import preferences

    return preferences.look_strict(bool((config().get("look") or {}).get("strict", True)))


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

    def allow_local(self) -> None:
        """Make room for one capture that is only compared on this Mac, so it takes none from the planner."""
        with self._lock:
            self.limit += 1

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
    dialog: str = ""

    @property
    def url(self) -> str:
        """Return the document address captured with its identity."""
        return self.binding.url


IGNORED_CONTENTS = 0


def _has_verified_document(snapshot: Snapshot, binding: Binding, bundle: str) -> bool:
    if binding.page is None:
        browsers = {name.lower() for name in config()["browser_bundles"]}
        return (not binding.path and binding.url == "" and bundle.lower() not in browsers
                and not any(element.in_web or element.role == "AXWebArea" for element in snapshot.elements))

    url = binding.url
    if not url or any(character.isspace() for character in url):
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


def _bind(snapshot: Snapshot, ignore_contents: bool) -> PictureContext | None:
    """Bind a complete read to its exact process, window and document, or None when it does not bind."""
    try:
        app = snapshot.app or {}
        pid, bundle = app.get("pid"), app.get("bundle_id")
        binding = snapshot.binding
        if type(pid) is not int or pid <= 0 or not bundle or privacy.normalize("app", bundle) != bundle.lower():
            return None

        is_hidden = snapshot.context_menu or (snapshot.scope and (strict() or snapshot.scope != SHEET))
        if not binding or binding.window is None or is_hidden:
            return None

        stats = snapshot.stats.get("window", {})
        if snapshot.stats.get("error") or stats.get("error"):
            return None

        # A read cut short hides what a privacy check would need, so it blocks only in strict mode.
        # Otherwise the picture is the remedy: a large page is exactly where the list falls short.
        if strict() and any(stats.get(key) for key in ("unread", "truncated")):
            return None

        if not _has_verified_document(snapshot, binding, bundle):
            return None

        if strict() and privacy.has_sensitive_content(snapshot):
            return None

        contents = IGNORED_CONTENTS if ignore_contents else _contents(snapshot)
        return PictureContext(pid, bundle, snapshot.window, binding, contents, snapshot.dialog or snapshot.scope)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
        return None


def capture_context(snapshot: Snapshot) -> PictureContext | None:
    """Bind a complete read to its exact process, window and document, content count included.

    Sensitive content blocks the capture while `strict` is on; the exact process, window and
    document are verified in both modes.
    """
    return _bind(snapshot, ignore_contents=False)


def take_context(snapshot: Snapshot) -> PictureContext | None:
    """Bind a read to the identity a capture is bound to, without the content count while not strict."""
    return _bind(snapshot, ignore_contents=not strict())


def is_safe_to_capture(snapshot: Snapshot) -> bool:
    """Reject missing identity, incomplete reads and sensitive content."""
    return capture_context(snapshot) is not None


def _identity(context: PictureContext) -> tuple[int, str, Binding]:
    return context.pid, context.bundle_id, context.binding


def recheck_before_sending(snapshot: Snapshot, before: PictureContext) -> bool:
    """Reapply privacy rules and compare exact identities on a fresh read."""
    return before is not None and capture_context(snapshot) == before


def still_matches(snapshot: Snapshot, before: PictureContext) -> bool:
    """Whether a fresh read is still the exact picture identity.

    While `strict` is off only the process, window and document are compared: a live page's
    content count changes by itself, so it is not part of the identity then.
    """
    if strict():
        return recheck_before_sending(snapshot, before)

    current = take_context(snapshot)
    return current is not None and before is not None and _identity(current) == _identity(before)
