from __future__ import annotations

from contextvars import ContextVar, Token

_ACTING_ON: ContextVar[str | None] = ContextVar("acting_on", default=None)

type ActingToken = Token[str | None]


def current() -> str | None:
    """Read the app the current execution context is acting on."""
    return _ACTING_ON.get()


def acting_on(bundle_id: str | None) -> ActingToken:
    """Select the target application's input mode for this execution context."""
    return _ACTING_ON.set(bundle_id or None)


def restore(token: ActingToken) -> None:
    """Restore the input mode that was active before the matching acting_on call."""
    _ACTING_ON.reset(token)
