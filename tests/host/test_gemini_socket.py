from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.host import gemini_socket

ROOT = Path(__file__).resolve().parent.parent.parent
KEY = "test-api-key"
ENDPOINT_URL = "wss://generativelanguage.googleapis.com/v1beta/interactions/live"
MAXIMUM_MESSAGE_BYTES = 1_048_576


class FakeNSObject:
    @classmethod
    def alloc(cls) -> FakeNSObject:
        return cls()
    def init(self) -> FakeNSObject:
        return self


def _request() -> SimpleNamespace:
    request = SimpleNamespace(url=None, headers={}, method=None)
    request.setHTTPMethod_ = lambda method: setattr(request, "method", method)
    request.setValue_forHTTPHeaderField_ = lambda value, field: request.headers.__setitem__(field, value)
    def initWithURL_(url: object) -> SimpleNamespace:
        request.url = url
        return request
    request.initWithURL_ = initWithURL_
    return request


def _message(kind: int, text: str | None = None, data: bytes | None = None) -> SimpleNamespace:
    return SimpleNamespace(type=lambda: kind, string=lambda: text, data=lambda: data)


def _message_allocator() -> SimpleNamespace:
    return SimpleNamespace(initWithString_=lambda text: _message(gemini_socket.MESSAGE_TYPE_STRING, text=text))


class FakeConfiguration:
    def __init__(self) -> None:
        self.settings: dict[str, object] = {}
    def __getattr__(self, name: str) -> Callable[[object], None]:
        return lambda value: self.settings.__setitem__(name.removeprefix("set").removesuffix("_"), value)

class FakeTask:
    def __init__(self) -> None:
        self.resumed = 0
        self.cancelled = 0
        self.sent: list[SimpleNamespace] = []
        self.receive_callbacks: list[Callable[[object, object], None]] = []
        self.queued: list[tuple[object, object]] = []
        self.receive_started = threading.Event()
        self.complete_sends = False
        self.send_error: object = None
    def setMaximumMessageSize_(self, size: int) -> None:
        self.maximum = size
    def resume(self) -> None:
        self.resumed += 1
    def sendMessage_completionHandler_(self, message: SimpleNamespace, callback: Callable[[object], None]) -> None:
        self.sent.append(message)
        if self.complete_sends:
            callback(self.send_error)
    def receiveMessageWithCompletionHandler_(self, callback: Callable[[object, object], None]) -> None:
        self.receive_callbacks.append(callback)
        self.receive_started.set()
        if self.queued:
            callback(*self.queued.pop(0))
    def cancel(self) -> None:
        self.cancelled += 1

class FakeSession:
    def __init__(self, delegate: object) -> None:
        self.delegate = delegate
        self.task = FakeTask()
        self.request: object = None
        self.invalidated = 0
    def webSocketTaskWithRequest_(self, request: object) -> FakeTask:
        self.request = request
        return self.task
    def invalidateAndCancel(self) -> None:
        self.invalidated += 1


class FakeFoundation:
    NSObject = FakeNSObject
    NSHTTPCookieAcceptPolicyNever = 1
    NSURLRequestReloadIgnoringLocalCacheData = 4
    def __init__(self) -> None:
        self.configurations: list[FakeConfiguration] = []
        self.sessions: list[FakeSession] = []
        self.session_arguments: list[tuple[object, object, object]] = []
        self.NSURL = SimpleNamespace(URLWithString_=lambda text: SimpleNamespace(text=text))
        self.NSMutableURLRequest = SimpleNamespace(alloc=_request)
        self.NSURLSessionConfiguration = SimpleNamespace(
            ephemeralSessionConfiguration=self._make_configuration)
        self.NSURLSession = SimpleNamespace(
            sessionWithConfiguration_delegate_delegateQueue_=self._make_session)
        self.NSURLSessionWebSocketMessage = SimpleNamespace(alloc=_message_allocator)
    def _make_configuration(self) -> FakeConfiguration:
        configuration = FakeConfiguration()
        self.configurations.append(configuration)
        return configuration
    def _make_session(self, configuration: FakeConfiguration, delegate: object,
                      queue: object) -> FakeSession:
        session = FakeSession(delegate)
        self.session_arguments.append((configuration, delegate, queue))
        self.sessions.append(session)
        return session


def _open_fake() -> tuple[gemini_socket.MacSocket, FakeFoundation, FakeTask]:
    foundation = FakeFoundation()
    socket = gemini_socket._open_with_foundation(foundation, KEY)
    return socket, foundation, foundation.sessions[0].task


def test_importing_gemini_socket_loads_no_native_framework() -> None:
    code = ("import sys; import runtime.host.gemini_socket; leaked = [name for name in "
            "('Foundation', 'objc', 'AppKit') if name in sys.modules]; assert not leaked, leaked")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("api_key", [
    "", " ", "key with space", " key", "key ", "key\tvalue", "key\nvalue", "key\x00value", "key\x7fvalue",
])
def test_open_socket_rejects_invalid_api_keys(api_key: str) -> None:
    with pytest.raises(OSError) as raised:
        gemini_socket.open_socket(api_key)

    assert str(raised.value) == "invalid api key"


def test_open_socket_uses_an_ephemeral_session_without_cookies_cache_or_credentials() -> None:
    _, foundation, _ = _open_fake()
    configuration = foundation.configurations[0]

    assert configuration.settings == {
        "HTTPCookieStorage": None, "HTTPShouldSetCookies": False, "URLCache": None,
        "HTTPCookieAcceptPolicy": FakeFoundation.NSHTTPCookieAcceptPolicyNever,
        "URLCredentialStorage": None,
        "RequestCachePolicy": FakeFoundation.NSURLRequestReloadIgnoringLocalCacheData,
    }
    assert foundation.session_arguments == [(configuration, foundation.sessions[0].delegate, None)]


def test_open_socket_requests_the_fixed_url_with_only_the_key_header() -> None:
    _, foundation, task = _open_fake()
    request = foundation.sessions[0].request

    assert request.url.text == ENDPOINT_URL
    assert request.method == "GET"
    assert request.headers == {"x-goog-api-key": KEY}
    assert task.resumed == 1 and task.maximum == 1_048_576


def test_the_redirect_delegate_rejects_http_redirects() -> None:
    _, foundation, _ = _open_fake()
    completions: list[object] = []

    foundation.sessions[0].delegate.URLSession_task_willPerformHTTPRedirection_newRequest_completionHandler_(
        None, None, None, _request(), completions.append)

    assert completions == [None]


def test_send_writes_a_text_message_and_waits_for_completion() -> None:
    socket, _, task = _open_fake()
    task.complete_sends = True

    socket.send("hola", 1.0)

    assert len(task.sent) == 1
    assert task.sent[0].type() == gemini_socket.MESSAGE_TYPE_STRING
    assert task.sent[0].string() == "hola"


def test_send_wraps_native_errors_without_leaking_secrets() -> None:
    socket, _, task = _open_fake()
    task.complete_sends = True
    task.send_error = RuntimeError(f"{KEY} {ENDPOINT_URL}")

    with pytest.raises(OSError) as raised:
        socket.send("hola", 1.0)

    assert str(raised.value) == "websocket send failed"
    assert raised.value.__cause__ is None


def test_send_raises_timeout_when_the_completion_does_not_arrive() -> None:
    socket, _, _ = _open_fake()

    with pytest.raises(TimeoutError):
        socket.send("hola", 0.001)


@pytest.mark.parametrize("message", [
    _message(gemini_socket.MESSAGE_TYPE_STRING, text="hola che"),
    _message(gemini_socket.MESSAGE_TYPE_DATA, data="hola che".encode()),
])
def test_receive_decodes_text_and_strict_utf8_binary_messages(message: SimpleNamespace) -> None:
    socket, _, task = _open_fake()
    task.queued.append((message, None))

    assert socket.receive(1.0) == "hola che"


@pytest.mark.parametrize("data", [b"\xff", b"\xc3", b"\xed\xa0\x80"])
def test_receive_rejects_invalid_utf8_binary_messages(data: bytes) -> None:
    socket, _, task = _open_fake()
    task.queued.append((_message(gemini_socket.MESSAGE_TYPE_DATA, data=data), None))

    with pytest.raises(OSError) as raised:
        socket.receive(1.0)

    assert str(raised.value) == "websocket message is not valid UTF-8"


def test_receive_enforces_the_one_mebibyte_message_limit() -> None:
    socket, _, task = _open_fake()
    exact = "a" * MAXIMUM_MESSAGE_BYTES
    task.queued.append((_message(gemini_socket.MESSAGE_TYPE_STRING, text=exact), None))
    task.queued.append((
        _message(gemini_socket.MESSAGE_TYPE_DATA, data=b"a" * (MAXIMUM_MESSAGE_BYTES + 1)), None))

    assert socket.receive(1.0) == exact
    with pytest.raises(OSError) as raised:
        socket.receive(1.0)

    assert str(raised.value) == "websocket message is too large"


def test_receive_timeout_reuses_the_same_pending_read_on_the_next_poll() -> None:
    socket, _, task = _open_fake()

    for _ in range(2):
        with pytest.raises(TimeoutError):
            socket.receive(0.001)
    assert len(task.receive_callbacks) == 1
    task.receive_callbacks[0](_message(gemini_socket.MESSAGE_TYPE_STRING, text="hola"), None)
    assert socket.receive(0.001) == "hola"
    assert len(task.receive_callbacks) == 1
    task.queued.append((_message(gemini_socket.MESSAGE_TYPE_STRING, text="next"), None))
    assert socket.receive(0.001) == "next"
    assert len(task.receive_callbacks) == 2


def test_receive_wraps_native_errors_without_leaking_secrets() -> None:
    socket, _, task = _open_fake()
    task.queued.append((None, RuntimeError(f"{KEY} {ENDPOINT_URL}")))

    with pytest.raises(OSError) as raised:
        socket.receive(1.0)

    assert str(raised.value) == "websocket receive failed"
    assert raised.value.__cause__ is None


def test_close_is_idempotent_and_rejects_later_operations() -> None:
    socket, foundation, task = _open_fake()

    socket.close()
    socket.close()

    assert task.cancelled == 1
    assert foundation.sessions[0].invalidated == 1
    with pytest.raises(OSError):
        socket.receive(0.001)
    with pytest.raises(OSError):
        socket.send("hola", 0.001)


def test_close_wakes_a_pending_receive() -> None:
    socket, _, task = _open_fake()
    errors: list[BaseException] = []

    def wait_for_message() -> None:
        try:
            socket.receive(2.0)
        except BaseException as error:
            errors.append(error)

    waiter = threading.Thread(target=wait_for_message)
    waiter.start()
    assert task.receive_started.wait(1.0)

    socket.close()
    waiter.join(1.0)

    assert not waiter.is_alive()
    assert isinstance(errors[0], OSError)
