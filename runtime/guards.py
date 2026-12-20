from collections.abc import Callable

from . import host
from .host import Guards
from .stop import GuardSet, GuardStop


def install(guards: Guards | None = None, on_stop: Callable[[], None] | None = None) -> GuardSet:
    """Start both guards against one reset-resistant stop flag.

    Args:
        guards: The platform watchers to build; the current host's by default.
        on_stop: Run the moment the stop key fires, before the next event is handled.

    Returns:
        The started guard set, with a warning for any watcher that would not start.
    """
    adapter = guards if guards is not None else host.current().guards
    stop = GuardStop()
    escape = adapter.escape_watcher(stop, on_stop=on_stop)
    if not escape.start():
        return GuardSet(stop, escape, None, ["the double-Escape stop key could not be installed"])

    takeover = adapter.takeover_watcher(stop)
    if not takeover.start():
        return GuardSet(stop, escape, None, ["the stop-on-user-input watcher could not be installed"])

    return GuardSet(stop, escape, takeover)


def require_healthy(guards: GuardSet | None) -> GuardSet:
    """Refuse execution when either tap is missing or lost."""
    if guards is not None and guards.is_healthy:
        return guards

    reasons = "; ".join(guards.warnings) if guards else ""
    reason = reasons or "a guard is missing or lost its event tap"
    raise PermissionError(f"the agent cannot act without its guards ({reason}): execution stays off")
