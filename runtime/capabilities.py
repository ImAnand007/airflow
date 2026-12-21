from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from enum import Enum
from functools import cache

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CAPABILITIES = os.path.join(ROOT, "data", "capabilities.yaml")


class BackgroundOperation(Enum):
    NAVIGATE_WINDOW = "navigate_window"
    PRESS_CONTROL = "press_control"
    TYPE_TEXT = "type_text"
    SCROLL = "scroll"
    KEY_COMBO = "key_combo"


class Support(Enum):
    OBSERVED = "observed"
    UNKNOWN = "unknown"


_NO_OPERATIONS: frozenset[BackgroundOperation] = frozenset()

EXCLUSION_SECONDS = 60.0
MAX_EXCLUSIONS = 256

_LEARNED_LOCK = threading.Lock()
_CLOCK: Callable[[], float] = time.monotonic
_EXCLUSIONS: dict[tuple[str, BackgroundOperation, str], float] = {}


def use_clock(clock: Callable[[], float]) -> None:
    """Set the monotonic clock learned exclusions measure with; a test passes a fake."""
    global _CLOCK
    _CLOCK = clock


def support(bundle_id: str, operation: BackgroundOperation) -> Support:
    """What has been observed about an app carrying out an operation in a background window."""
    if operation is BackgroundOperation.NAVIGATE_WINDOW and _scripts_a_window(bundle_id):
        return Support.OBSERVED

    if operation in _observed_operations().get(bundle_id, _NO_OPERATIONS):
        return Support.OBSERVED

    return Support.UNKNOWN


def can_work_in_background(bundle_id: str, operation: BackgroundOperation) -> bool:
    """Whether an app is observed to carry out an operation in a background window.

    Unknown is not a yes: the caller abstains instead of trying.
    """
    return support(bundle_id, operation) is Support.OBSERVED


def mark_unverified(bundle_id: str, operation: BackgroundOperation, via: str) -> None:
    """Remember a strategy that did not verify for this app and operation for a short while."""
    if not bundle_id:
        return

    now = _CLOCK()
    with _LEARNED_LOCK:
        _discard_expired(now)
        _EXCLUSIONS[(bundle_id, operation, via)] = now + EXCLUSION_SECONDS
        _trim_excess()


def was_unverified(bundle_id: str, operation: BackgroundOperation, via: str) -> bool:
    """Whether a strategy failed verification recently for this app and operation."""
    key = (bundle_id, operation, via)
    with _LEARNED_LOCK:
        expires_at = _EXCLUSIONS.get(key)
        if expires_at is None:
            return False

        if expires_at <= _CLOCK():
            _EXCLUSIONS.pop(key, None)
            return False

        return True


def forget_failures(bundle_id: str | None = None) -> None:
    """Clear the session's learned failures, for one app or for every app."""
    with _LEARNED_LOCK:
        if bundle_id is None:
            _EXCLUSIONS.clear()
            return

        for key in [key for key in _EXCLUSIONS if key[0] == bundle_id]:
            _EXCLUSIONS.pop(key)


def _discard_expired(now: float) -> None:
    for key in [key for key, expires_at in _EXCLUSIONS.items() if expires_at <= now]:
        _EXCLUSIONS.pop(key)


def _trim_excess() -> None:
    while len(_EXCLUSIONS) > MAX_EXCLUSIONS:
        oldest = min(_EXCLUSIONS.items(), key=lambda entry: entry[1])[0]
        _EXCLUSIONS.pop(oldest)


@cache
def _observed_operations() -> dict[str, frozenset[BackgroundOperation]]:
    """data/capabilities.yaml, keyed by bundle id, read once and parsed into operations."""
    from .host import platformdata

    document = platformdata.read_document(_CAPABILITIES, "capabilities")
    return {str(bundle_id): _operations(entries) for bundle_id, entries in document.items()}


def _operations(entries: object) -> frozenset[BackgroundOperation]:
    if not isinstance(entries, list):
        raise ValueError("an app in data/capabilities.yaml must list its operations")

    return frozenset(BackgroundOperation(str(name)) for name in entries)


def _scripts_a_window(bundle_id: str) -> bool:
    from .fast import config
    return bool(bundle_id) and bundle_id in (config().get("browser_scripting") or {})
