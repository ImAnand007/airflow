from __future__ import annotations

from enum import Enum


class BackgroundOperation(Enum):
    NAVIGATE_WINDOW = "navigate_window"
    EDIT_NAME_FIELD = "edit_name_field"


class Support(Enum):
    OBSERVED = "observed"
    UNKNOWN = "unknown"


# Apps observed to carry out an operation in a window that is not in front. Anything not listed is
# unknown, and a command abstains rather than try an operation an app has not been seen to support.
_OBSERVED_OPERATIONS = {
    "com.apple.finder": frozenset({BackgroundOperation.EDIT_NAME_FIELD}),
}
_NO_OPERATIONS: frozenset[BackgroundOperation] = frozenset()


def support(bundle_id: str, operation: BackgroundOperation) -> Support:
    """What has been observed about an app carrying out an operation in a background window."""
    if operation is BackgroundOperation.NAVIGATE_WINDOW and _scripts_a_window(bundle_id):
        return Support.OBSERVED

    if operation in _OBSERVED_OPERATIONS.get(bundle_id, _NO_OPERATIONS):
        return Support.OBSERVED

    return Support.UNKNOWN


def can_work_in_background(bundle_id: str, operation: BackgroundOperation) -> bool:
    """Whether an app is observed to carry out an operation in a background window.

    Unknown is not a yes: the caller abstains instead of trying.
    """
    return support(bundle_id, operation) is Support.OBSERVED


def _scripts_a_window(bundle_id: str) -> bool:
    from .fast import config
    return bool(bundle_id) and bundle_id in (config().get("browser_scripting") or {})
