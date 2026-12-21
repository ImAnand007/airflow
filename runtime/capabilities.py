from __future__ import annotations

import os
import threading
from enum import Enum
from functools import cache

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CAPABILITIES = os.path.join(ROOT, "data", "capabilities.yaml")


class BackgroundOperation(Enum):
    NAVIGATE_WINDOW = "navigate_window"
    EDIT_NAME_FIELD = "edit_name_field"
    PRESS_CONTROL = "press_control"
    TYPE_TEXT = "type_text"
    SCROLL = "scroll"
    KEY_COMBO = "key_combo"


class Support(Enum):
    OBSERVED = "observed"
    UNKNOWN = "unknown"


_NO_OPERATIONS: frozenset[BackgroundOperation] = frozenset()
_NO_STRATEGIES: frozenset[str] = frozenset()

# What the session learned the hard way: a strategy that did not verify for an app and operation is
# not tried again until it verifies, so a slow or refusing app is not asked twice.
_LEARNED_LOCK = threading.Lock()
_UNVERIFIED: dict[tuple[str, BackgroundOperation], set[str]] = {}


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
    """Remember a strategy that did not verify for this app and operation in this session."""
    if not bundle_id:
        return

    with _LEARNED_LOCK:
        _UNVERIFIED.setdefault((bundle_id, operation), set()).add(via)


def was_unverified(bundle_id: str, operation: BackgroundOperation, via: str) -> bool:
    """Whether a strategy failed verification for this app and operation in this session."""
    with _LEARNED_LOCK:
        return via in _UNVERIFIED.get((bundle_id, operation), _NO_STRATEGIES)


def forget_failures(bundle_id: str | None = None) -> None:
    """Clear the session's learned failures, for one app or for every app."""
    with _LEARNED_LOCK:
        if bundle_id is None:
            _UNVERIFIED.clear()
            return
        for key in [key for key in _UNVERIFIED if key[0] == bundle_id]:
            _UNVERIFIED.pop(key)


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
