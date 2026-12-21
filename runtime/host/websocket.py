from __future__ import annotations

import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache

MAXIMUM_MESSAGE_BYTES = 1_048_576
MESSAGE_TYPE_DATA = 0
MESSAGE_TYPE_STRING = 1
CLOSED = "websocket is closed"
OPEN_FAILED = "could not open websocket"
SEND_FAILED = "websocket send failed"
RECEIVE_FAILED = "websocket receive failed"
INVALID_MESSAGE = "invalid websocket message"
MESSAGE_TOO_LARGE = "websocket message is too large"
INVALID_UTF8 = "websocket message is not valid UTF-8"
SEND_TIMEOUT = "websocket send timed out"
RECEIVE_TIMEOUT = "websocket receive timed out"
CLOSE_FAILED = "websocket close failed"


@dataclass(eq=False)
class _Operation:
    event: threading.Event = field(default_factory=threading.Event)
    text: str | None = None
    error_message: str | None = None


class Socket:
    def __init__(self, task: object, session: object,
                 make_text_message: Callable[[str], object]) -> None:
        self._task = task
        self._session = session
        self._make_text_message = make_text_message
        self._lock = threading.Lock()
        self._operations: set[_Operation] = set()
        self._pending_receive: _Operation | None = None
        self._is_closed = False

    def send(self, text: str, timeout: float) -> None:
        """Send UTF-8 text, raising TimeoutError or OSError on failure."""
        check_text(text)

        try:
            message = self._make_text_message(text)
        except Exception:  # noqa: BLE001  native errors can carry the key or URL
            raise OSError(SEND_FAILED) from None

        with self._lock:
            if self._is_closed:
                raise OSError(CLOSED)

            operation = _Operation()
            self._operations.add(operation)

        try:
            self._task.sendMessage_completionHandler_(
                message, lambda error: self._finish_send(operation, error))
        except Exception:  # noqa: BLE001  native errors can carry the key or URL
            self._complete(operation, error_message=SEND_FAILED)
            raise OSError(SEND_FAILED) from None

        if not operation.event.wait(timeout):
            raise TimeoutError(SEND_TIMEOUT)

        self._consume_error(operation)

    def receive(self, timeout: float) -> str:
        """Return one text or strict UTF-8 binary message, keeping a timed-out read pending."""
        operation, should_start = self._reserve_receive()

        if should_start:
            self._start_receive(operation)

        if not operation.event.wait(timeout):
            raise TimeoutError(RECEIVE_TIMEOUT)

        with self._lock:
            if self._pending_receive is operation:
                self._pending_receive = None

            self._operations.discard(operation)
            error_message = operation.error_message
            text = operation.text

        if error_message is not None:
            raise OSError(error_message)

        if text is None:
            raise OSError(INVALID_MESSAGE)

        return text

    def close(self) -> None:
        """Cancel the task and invalidate the session once; safe to call again."""
        with self._lock:
            if self._is_closed:
                return

            self._is_closed = True
            pending_operations = tuple(self._operations)
            self._operations.clear()
            self._pending_receive = None

        for operation in pending_operations:
            self._complete(operation, error_message=CLOSED)

        has_failure = False

        try:
            self._task.cancel()
        except Exception:  # noqa: BLE001  close must still invalidate the session
            has_failure = True

        try:
            self._session.invalidateAndCancel()
        except Exception:  # noqa: BLE001  platform errors can carry the key or URL
            has_failure = True

        if has_failure:
            raise OSError(CLOSE_FAILED)

    def _reserve_receive(self) -> tuple[_Operation, bool]:
        with self._lock:
            if self._is_closed:
                raise OSError(CLOSED)

            if self._pending_receive is not None:
                return self._pending_receive, False

            operation = _Operation()
            self._pending_receive = operation
            self._operations.add(operation)
            return operation, True

    def _start_receive(self, operation: _Operation) -> None:
        try:
            self._task.receiveMessageWithCompletionHandler_(
                lambda message, error: self._finish_receive(operation, message, error))
        except Exception:  # noqa: BLE001  native errors can carry the key or URL
            self._complete(operation, error_message=RECEIVE_FAILED)
            with self._lock:
                if self._pending_receive is operation:
                    self._pending_receive = None

            raise OSError(RECEIVE_FAILED) from None

    def _finish_send(self, operation: _Operation, error: object) -> None:
        self._complete(operation, error_message=SEND_FAILED if error is not None else None)

    def _finish_receive(self, operation: _Operation, message: object, error: object) -> None:
        if error is not None or message is None:
            self._complete(operation, error_message=RECEIVE_FAILED)
            return

        try:
            text = _decode_message(message)
        except OSError as decode_error:
            self._complete(operation, error_message=str(decode_error))
            return

        self._complete(operation, text=text)

    def _complete(self, operation: _Operation, *, text: str | None = None,
                  error_message: str | None = None) -> None:
        with self._lock:
            if operation.event.is_set():
                return

            operation.text = text
            operation.error_message = error_message
            operation.event.set()
            self._operations.discard(operation)

    def _consume_error(self, operation: _Operation) -> None:
        with self._lock:
            self._operations.discard(operation)
            error_message = operation.error_message

        if error_message is not None:
            raise OSError(error_message)


def check_text(text: object) -> str:
    """Return the text when it is a string within the message cap, else fail closed."""
    if not isinstance(text, str):
        raise OSError(INVALID_MESSAGE)

    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError:
        raise OSError(INVALID_UTF8) from None

    if len(encoded) > MAXIMUM_MESSAGE_BYTES:
        raise OSError(MESSAGE_TOO_LARGE)

    return text


def _decode_message(message: object) -> str:
    try:
        message_type = int(message.type())
        if message_type == MESSAGE_TYPE_STRING:
            text = message.string()
        elif message_type == MESSAGE_TYPE_DATA:
            binary = message.data()
        else:
            raise ValueError
    except Exception:  # noqa: BLE001  untrusted native message shape must fail closed
        raise OSError(INVALID_MESSAGE) from None

    if message_type == MESSAGE_TYPE_STRING:
        return check_text(text)

    return decode_binary(binary)


def decode_binary(data: object) -> str:
    """Return strict UTF-8 text from a binary message, else fail closed."""
    if data is None:
        raise OSError(INVALID_MESSAGE)

    try:
        encoded = bytes(data)
    except (TypeError, ValueError):
        raise OSError(INVALID_MESSAGE) from None

    if len(encoded) > MAXIMUM_MESSAGE_BYTES:
        raise OSError(MESSAGE_TOO_LARGE)

    try:
        return encoded.decode("utf-8")
    except UnicodeDecodeError:
        raise OSError(INVALID_UTF8) from None


@cache
def _redirect_delegate_type(base_class: type) -> type:
    class FreefallRedirectDelegate(base_class):
        def URLSession_task_willPerformHTTPRedirection_newRequest_completionHandler_(
            self, session: object, task: object, response: object, new_request: object,
            completion_handler: Callable[[object | None], None],
        ) -> None:
            completion_handler(None)

    return FreefallRedirectDelegate


def open_with_foundation(foundation: object, url: str, headers: Mapping[str, str]) -> Socket:
    """Open the WebSocket over a Foundation object, used by platform adapters and tests."""
    configuration = foundation.NSURLSessionConfiguration.ephemeralSessionConfiguration()
    configuration.setHTTPCookieStorage_(None)
    configuration.setHTTPShouldSetCookies_(False)
    configuration.setHTTPCookieAcceptPolicy_(foundation.NSHTTPCookieAcceptPolicyNever)
    configuration.setURLCache_(None)
    configuration.setURLCredentialStorage_(None)
    configuration.setRequestCachePolicy_(foundation.NSURLRequestReloadIgnoringLocalCacheData)
    target = foundation.NSURL.URLWithString_(url)
    request = foundation.NSMutableURLRequest.alloc().initWithURL_(target)
    request.setHTTPMethod_("GET")

    for field_name, value in headers.items():
        request.setValue_forHTTPHeaderField_(value, field_name)

    delegate_type = _redirect_delegate_type(foundation.NSObject)
    delegate = delegate_type.alloc().init()
    session = foundation.NSURLSession.sessionWithConfiguration_delegate_delegateQueue_(
        configuration, delegate, None)
    task = session.webSocketTaskWithRequest_(request)
    task.setMaximumMessageSize_(MAXIMUM_MESSAGE_BYTES)
    task.resume()
    message_class = foundation.NSURLSessionWebSocketMessage

    def make_text_message(text: str) -> object:
        return message_class.alloc().initWithString_(text)

    return Socket(task, session, make_text_message)


def _opener(platform: str) -> Callable[[str, Mapping[str, str]], Socket]:
    """Return the transport opener for the platform, loading it only for that platform."""
    if platform == "win32":
        from .windows.socket import open_socket
        return open_socket

    def open_over_foundation(url: str, headers: Mapping[str, str]) -> Socket:
        try:
            import Foundation
            return open_with_foundation(Foundation, url, headers)
        except Exception:  # noqa: BLE001  native errors can carry the key or URL
            raise OSError(OPEN_FAILED) from None

    return open_over_foundation


def open_socket(url: str, headers: Mapping[str, str]) -> Socket:
    """Open a WebSocket over the platform client without loading it until called."""
    return _opener(sys.platform)(url, headers)
