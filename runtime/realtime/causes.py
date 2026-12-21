from __future__ import annotations

from ..host import failure
from . import codes
from .schema import RealtimeError

_CATEGORY_CODES = {
    failure.KEY_FAILURE: codes.LIVE_KEY,
    failure.CONNECTION_FAILURE: codes.LIVE_CONNECTION,
    failure.TIMEOUT_FAILURE: codes.LIVE_TIMEOUT,
    failure.AUTH_FAILURE: codes.LIVE_AUTH,
    failure.QUOTA_FAILURE: codes.LIVE_QUOTA,
    failure.SETUP_FAILURE: codes.LIVE_SETUP,
}


def warning_for(error: BaseException) -> str:
    """Return the stable safe wire code for a startup failure."""
    return code_for(error)


def code_for(error: BaseException) -> str:
    """Map a typed transport or runtime error to its stable wire code."""
    if isinstance(error, RealtimeError):
        return error.code if error.code in codes.ALL_CODES else codes.LIVE_CONNECTION
    if isinstance(error, TimeoutError):
        return codes.LIVE_TIMEOUT
    if isinstance(error, failure.SocketFailure):
        return _CATEGORY_CODES.get(error.category, codes.LIVE_CONNECTION)
    return codes.LIVE_CONNECTION


def sanitised_error(message: str, error: BaseException) -> RealtimeError:
    """Build a RealtimeError that keeps only a safe message and failure category."""
    return RealtimeError(message, code_for(error))
