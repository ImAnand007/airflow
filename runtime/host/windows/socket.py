from __future__ import annotations

import logging
import ssl
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from urllib.parse import urlsplit

from ..websocket import (
    CLOSED,
    CLOSE_FAILED,
    INVALID_MESSAGE,
    MAXIMUM_MESSAGE_BYTES,
    OPEN_FAILED,
    RECEIVE_FAILED,
    RECEIVE_TIMEOUT,
    SEND_FAILED,
    SEND_TIMEOUT,
    check_text,
    decode_binary,
)

OPEN_TIMEOUT_SECONDS = 8.0
CLOSE_TIMEOUT_SECONDS = 1.0
INSECURE_URL_MESSAGE = "websocket url must use wss"
LOGGER_NAME = "freefall.windows.websocket"


@dataclass(eq=False)
class _Operation:
    event: threading.Event = field(default_factory=threading.Event)
    error_message: str | None = None


class Socket:
    def __init__(self, connection: object,
                 close_timeout: float = CLOSE_TIMEOUT_SECONDS) -> None:
        self._connection = connection
        self._close_timeout = close_timeout
        self._lock = threading.Lock()
        self._is_closed = False

    def send(self, text: str, timeout: float) -> None:
        """Send UTF-8 text, raising TimeoutError or OSError on failure."""
        message = check_text(text)

        with self._lock:
            if self._is_closed:
                raise OSError(CLOSED)

            connection = self._connection

        operation = _Operation()
        worker = threading.Thread(target=_write, args=(connection, message, operation), daemon=True)
        worker.start()

        if not operation.event.wait(timeout):
            raise TimeoutError(SEND_TIMEOUT)

        if operation.error_message is not None:
            raise OSError(operation.error_message)

    def receive(self, timeout: float) -> str:
        """Return one text or strict UTF-8 binary message, raising TimeoutError on timeout."""
        with self._lock:
            if self._is_closed:
                raise OSError(CLOSED)

            connection = self._connection

        try:
            message = connection.recv(timeout)
        except TimeoutError:
            raise TimeoutError(RECEIVE_TIMEOUT) from None
        except Exception:  # noqa: BLE001  native errors can carry the key or URL
            self._raise_receive_failure()

        return _decode(message)

    def close(self) -> None:
        """Close the connection once within a bounded wait; safe to call again."""
        with self._lock:
            if self._is_closed:
                return

            self._is_closed = True
            connection = self._connection
            close_timeout = self._close_timeout

        operation = _Operation()
        worker = threading.Thread(target=_close, args=(connection, operation), daemon=True)
        worker.start()

        if not operation.event.wait(close_timeout):
            raise OSError(CLOSE_FAILED)

        if operation.error_message is not None:
            raise OSError(operation.error_message)

    def _raise_receive_failure(self) -> None:
        with self._lock:
            is_closed = self._is_closed

        raise OSError(CLOSED if is_closed else RECEIVE_FAILED) from None


def _write(connection: object, text: str, operation: _Operation) -> None:
    try:
        connection.send(text)
    except Exception:  # noqa: BLE001  native errors can carry the key or URL
        operation.error_message = SEND_FAILED
    finally:
        operation.event.set()


def _close(connection: object, operation: _Operation) -> None:
    try:
        connection.close()
    except Exception:  # noqa: BLE001  native errors can carry the key or URL
        operation.error_message = CLOSE_FAILED
    finally:
        operation.event.set()


def _decode(message: object) -> str:
    if isinstance(message, str):
        return check_text(message)

    if isinstance(message, bytes):
        return decode_binary(message)

    raise OSError(INVALID_MESSAGE)


def _require_secure_url(url: object) -> None:
    try:
        is_secure = isinstance(url, str) and urlsplit(url).scheme == "wss"
    except ValueError:
        is_secure = False

    if not is_secure:
        raise OSError(INSECURE_URL_MESSAGE)


def _strict_tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    return context


@cache
def _silent_logger() -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    logger.disabled = True
    return logger


@cache
def _no_redirect_connector(base_class: type) -> type:
    class StrictConnector(base_class):
        def process_redirect(self, exception: Exception) -> Exception:
            return exception

    return StrictConnector


def open_with_connector(connector_class: type, url: str, headers: Mapping[str, str]) -> Socket:
    """Open a WebSocket over a websockets connector class, used by the opener and tests."""
    _require_secure_url(url)

    try:
        connector = _no_redirect_connector(connector_class)(
            url,
            ssl=_strict_tls_context(),
            additional_headers=dict(headers),
            proxy=None,
            max_size=MAXIMUM_MESSAGE_BYTES,
            open_timeout=OPEN_TIMEOUT_SECONDS,
            close_timeout=CLOSE_TIMEOUT_SECONDS,
            logger=_silent_logger(),
        )
        connection = connector.connect()
    except Exception:  # noqa: BLE001  native errors can carry the key or URL
        raise OSError(OPEN_FAILED) from None

    connection.pending_legacy_warning = False
    return Socket(connection)


def open_socket(url: str, headers: Mapping[str, str]) -> Socket:
    """Open a WebSocket over the websockets client without importing it until called."""
    _require_secure_url(url)

    try:
        from websockets.sync.client import reconnect
    except Exception:  # noqa: BLE001  a missing client must fail closed without leaking the url
        raise OSError(OPEN_FAILED) from None

    return open_with_connector(reconnect, url, headers)
