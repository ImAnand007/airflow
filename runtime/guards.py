from . import keys
from .stop import EscapeWatcher, GuardSet, GuardStop
from .takeover import TakeoverWatcher


def install() -> GuardSet:
    """Start both guards against one reset-resistant stop flag."""
    keys.warm()
    stop = GuardStop()
    escape = EscapeWatcher(stop)
    if not escape.start():
        return GuardSet(stop, escape, None, ["the double-Escape stop key could not be installed"])

    takeover = TakeoverWatcher(stop)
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
