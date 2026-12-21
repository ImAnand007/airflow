from __future__ import annotations

from collections.abc import Callable

from . import capabilities, wire
from .typed_command import TypedCommandLease

HISTORY_BUSY_MESSAGE = "cannot clear history while another command is already running; try again"


def handle_history_clear(live: object, send: Callable[[object], object], *, is_busy: bool = False) -> None:
    """Clear history while holding command ownership through the acknowledgment."""
    lease = TypedCommandLease(live)
    if is_busy or not lease.acquire():
        send(wire.Error(HISTORY_BUSY_MESSAGE, False))
        return

    try:
        entries = _clear_live_history(live)
        send(wire.HistoryCleared(entries))
    finally:
        lease.release()


def _clear_live_history(live: object) -> int:
    recent = getattr(live, "recent", None)
    if recent is not None:
        recent.clear()

    capabilities.forget_failures()

    clear = getattr(live, "clear_history", None)
    if clear is not None:
        return clear()

    from .history import clear_decisions
    from .plancache import PlanCache

    return PlanCache().clear() + clear_decisions()
