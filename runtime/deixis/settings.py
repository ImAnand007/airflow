from __future__ import annotations

from ..fast import config


def is_enabled() -> bool:
    """data/fast.yaml: deixis.enabled (on unless it says otherwise)."""
    return bool((config().get("deixis") or {}).get("enabled", True))
