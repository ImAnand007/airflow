from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

UNTRUSTED_WRITE_ERROR = "memory cannot be changed by a model or external tool"
_UNTRUSTED: ContextVar[bool] = ContextVar("freefall_untrusted", default=False)


def trusted() -> bool:
    """Whether the current caller is the local user rather than a model or external tool."""
    return not _UNTRUSTED.get()


@contextmanager
def untrusted() -> Iterator[None]:
    """Mark the current context as a model or external caller and reset it on exit."""
    token = _UNTRUSTED.set(True)
    try:
        yield
    finally:
        _UNTRUSTED.reset(token)


def require_trusted() -> None:
    """Reject memory changes from an untrusted caller."""
    if trusted():
        return

    raise PermissionError(UNTRUSTED_WRITE_ERROR)
