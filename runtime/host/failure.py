from __future__ import annotations

KEY_FAILURE = "key"
CONNECTION_FAILURE = "connection"
TIMEOUT_FAILURE = "timeout"
AUTH_FAILURE = "auth"
QUOTA_FAILURE = "quota"
SETUP_FAILURE = "setup"

NSURL_ERROR_DOMAIN = "NSURLErrorDomain"
NSURL_ERROR_TIMED_OUT = -1001
NSURL_AUTHENTICATION_CODES = frozenset((-1012, -1013))
AUTHENTICATION_STATUSES = frozenset((401, 403))
QUOTA_STATUSES = frozenset((402, 429))
REQUEST_TIMEOUT_STATUS = 408
CLIENT_ERROR_MINIMUM = 400
SERVER_ERROR_MINIMUM = 500
MINIMUM_HTTP_STATUS = 100
MAXIMUM_HTTP_STATUS = 599


class SocketFailure(OSError):
    def __init__(self, message: str, category: str = CONNECTION_FAILURE,
                 status: int | None = None) -> None:
        super().__init__(message)
        self.category = category
        self.status = status


def category_for_status(status: int | None) -> str:
    """Return the safe failure category for an HTTP status seen during a handshake."""
    if status in AUTHENTICATION_STATUSES:
        return AUTH_FAILURE
    if status in QUOTA_STATUSES:
        return QUOTA_FAILURE
    if status == REQUEST_TIMEOUT_STATUS:
        return TIMEOUT_FAILURE
    if status is not None and CLIENT_ERROR_MINIMUM <= status < SERVER_ERROR_MINIMUM:
        return SETUP_FAILURE
    return CONNECTION_FAILURE


def native_failure(message: str, error: object, task: object) -> SocketFailure:
    """Map a native failure to a sanitized typed error without retaining its text."""
    status = _task_status(task)
    code = _native_code(error)
    category = category_for_status(status)
    if code == NSURL_ERROR_TIMED_OUT:
        category = TIMEOUT_FAILURE
    elif code in NSURL_AUTHENTICATION_CODES and category == CONNECTION_FAILURE:
        category = AUTH_FAILURE
    return SocketFailure(message, category, status)


def _task_status(task: object) -> int | None:
    response = _field(task, "response")
    if response is None:
        return None
    status = _integer_field(response, "statusCode")
    if status is None or not MINIMUM_HTTP_STATUS <= status <= MAXIMUM_HTTP_STATUS:
        return None
    return status


def _native_code(error: object) -> int | None:
    domain = _field(error, "domain")
    if domain is not None and domain != NSURL_ERROR_DOMAIN:
        return None
    return _integer_field(error, "code")


def _integer_field(target: object, name: str) -> int | None:
    value = _field(target, name)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _field(target: object, name: str) -> object | None:
    try:
        value = getattr(target, name)
    except Exception:  # noqa: BLE001  native error shape is untrusted
        return None
    if not callable(value):
        return value
    try:
        return value()
    except Exception:  # noqa: BLE001  native error shape is untrusted
        return None
