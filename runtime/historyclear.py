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
        send(wire.HistoryCleared(_clear_live_history(live)))
    except OSError as error:                 # a file that is not safe to touch, or held by another process
        send(wire.Error(str(error), False))
    finally:
        lease.release()


def clear_learnt(logs: str | None = None) -> int:
    """Remove what past requests taught, the decision log (in the folder a test gives) and the world, and count it."""
    from .history import clear_decisions
    from .world import store

    return clear_decisions(logs) + store.clear()


def _clear_live_history(live: object) -> int:
    recent = getattr(live, "recent", None)
    if recent is not None:
        recent.clear()

    capabilities.forget_failures()

    clear = getattr(live, "clear_history", None)
    if clear is not None:
        return clear()

    from .plancache import PlanCache

    return PlanCache().clear() + clear_learnt()
