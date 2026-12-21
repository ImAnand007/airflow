from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime.host import gemini_socket
from runtime.host.failure import (
    AUTH_FAILURE,
    CONNECTION_FAILURE,
    KEY_FAILURE,
    QUOTA_FAILURE,
    SETUP_FAILURE,
    TIMEOUT_FAILURE,
    SocketFailure,
)

KEY = "test-api-key"
ENDPOINT_URL = "wss://generativelanguage.googleapis.com/v1beta/interactions/live"


class FakeObject:
    @classmethod
    def alloc(cls) -> FakeObject:
        return cls()

    def init(self) -> FakeObject:
        return self


class FakeResponse:
    def __init__(self, status: int) -> None:
        self._status = status

    def statusCode(self) -> int:
        return self._status


class FakeError:
    def __init__(self, code: int, domain: str = "NSURLErrorDomain") -> None:
        self._code = code
        self._domain = domain

    def code(self) -> int:
        return self._code

    def domain(self) -> str:
        return self._domain


class FakeTask:
    def __init__(self) -> None:
        self.response_object: FakeResponse | None = None
        self.send_failure: object = None
        self.receive_failure: object = None

    def setMaximumMessageSize_(self, size: int) -> None:
        return None

    def resume(self) -> None:
        return None

    def response(self) -> FakeResponse | None:
        return self.response_object

    def sendMessage_completionHandler_(self, message: object,
                                      callback: Callable[[object], None]) -> None:
        callback(self.send_failure)

    def receiveMessageWithCompletionHandler_(
            self, callback: Callable[[object, object], None]) -> None:
        callback(None, self.receive_failure)

    def cancel(self) -> None:
        return None


class FakeSession:
    def __init__(self, task: FakeTask) -> None:
        self.task = task

    def webSocketTaskWithRequest_(self, request: object) -> FakeTask:
        return self.task

    def invalidateAndCancel(self) -> None:
        return None


class FakeConfiguration:
    def __getattr__(self, name: str) -> Callable[[object], None]:
        return lambda value: None


class FakeFoundation:
    NSObject = FakeObject
    NSHTTPCookieAcceptPolicyNever = 1
    NSURLRequestReloadIgnoringLocalCacheData = 1

    def __init__(self, task: FakeTask) -> None:
        self.task = task
        self.NSURL = SimpleNamespace(URLWithString_=lambda text: SimpleNamespace(text=text))
        self.NSMutableURLRequest = SimpleNamespace(
            alloc=lambda: SimpleNamespace(
                initWithURL_=lambda url: SimpleNamespace(
                    setHTTPMethod_=lambda method: None,
                    setValue_forHTTPHeaderField_=lambda value, field: None,
                    headers={},
                    url=url,
                )))
        self.NSURLSessionConfiguration = SimpleNamespace(
            ephemeralSessionConfiguration=lambda: FakeConfiguration())
        self.NSURLSession = SimpleNamespace(
            sessionWithConfiguration_delegate_delegateQueue_=lambda c, d, q: FakeSession(self.task))
        self.NSURLSessionWebSocketMessage = SimpleNamespace(
            alloc=lambda: SimpleNamespace(initWithString_=lambda text: SimpleNamespace(
                type=lambda: 1, string=lambda: text, data=lambda: None)))


def _failing_send(status: int | None, error: object) -> SocketFailure:
    task = FakeTask()
    if status is not None:
        task.response_object = FakeResponse(status)
    task.send_failure = error
    socket = gemini_socket._open_with_foundation(FakeFoundation(task), KEY)

    with pytest.raises(SocketFailure) as raised:
        socket.send("hello", 1.0)

    return raised.value


@pytest.mark.parametrize("status, category", [
    (401, AUTH_FAILURE),
    (402, QUOTA_FAILURE),
    (403, AUTH_FAILURE),
    (408, TIMEOUT_FAILURE),
    (429, QUOTA_FAILURE),
    (400, SETUP_FAILURE),
    (404, SETUP_FAILURE),
    (500, CONNECTION_FAILURE),
    (503, CONNECTION_FAILURE),
])
def test_native_http_statuses_map_to_typed_failure_categories(status: int, category: str) -> None:
    failure = _failing_send(status, RuntimeError("native detail"))

    assert failure.category == category
    assert failure.status == status
    assert str(failure) == "websocket send failed"
    assert failure.__cause__ is None


@pytest.mark.parametrize("code, category", [
    (-1001, TIMEOUT_FAILURE),
    (-1012, AUTH_FAILURE),
    (-1013, AUTH_FAILURE),
    (-1004, CONNECTION_FAILURE),
    (-1009, CONNECTION_FAILURE),
])
def test_known_native_error_codes_map_to_typed_failure_categories(code: int, category: str) -> None:
    failure = _failing_send(None, FakeError(code))

    assert failure.category == category
    assert failure.status is None


def test_a_native_failure_never_exposes_the_key_url_or_native_text() -> None:
    native_error = FakeError(-1001)
    native_error.localizedDescription = f"{KEY} {ENDPOINT_URL} provider secret"
    failure = _failing_send(None, native_error)

    for leaked in (KEY, ENDPOINT_URL, "provider secret"):
        assert leaked not in str(failure)
        assert leaked not in repr(failure)

    assert failure.args == ("websocket send failed",)


def test_native_receive_failures_keep_the_same_safe_status_category() -> None:
    task = FakeTask()
    task.response_object = FakeResponse(403)
    task.receive_failure = RuntimeError(f"{KEY} {ENDPOINT_URL}")
    socket = gemini_socket._open_with_foundation(FakeFoundation(task), KEY)

    with pytest.raises(SocketFailure) as raised:
        socket.receive(1.0)

    assert raised.value.category == AUTH_FAILURE
    assert str(raised.value) == "websocket receive failed"
    assert raised.value.__cause__ is None


def test_an_invalid_key_is_a_typed_key_failure() -> None:
    with pytest.raises(SocketFailure) as raised:
        gemini_socket._open_with_foundation(FakeFoundation(FakeTask()), " key")

    assert raised.value.category == KEY_FAILURE
    assert str(raised.value) == "invalid api key"
