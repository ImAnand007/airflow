from __future__ import annotations

from ..snapshot import Snapshot
from .schema import Routine


def is_valid(app: str, place: str) -> bool:
    """Whether a place ties a routine to one window or document, not just to its app."""
    candidate = (place or "").strip()
    return bool(candidate) and candidate != (app or "").strip()


def matches(routine: Routine, snapshot: Snapshot) -> bool:
    """Require the recorded place and a usable window or document binding."""
    binding = snapshot.binding
    if not routine.app or snapshot.app.get("bundle_id") != routine.app or binding is None:
        return False
    if not is_valid(routine.app, routine.place) or not snapshot.app.get("pid") or binding.window is None:
        return False
    if binding.page is not None:
        return bool(binding.url) and binding.url == routine.place
    return bool(snapshot.window) and snapshot.window == routine.place
